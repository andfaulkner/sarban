# PAYM-17456 - Scaffold `payment-sdk-react-native` in payment-sdk-workspaces

Companion plan doc for the chain `docs/prompts/rn-package-scaffold-prompt.md`. Every chain step reads this file first and appends a dated `## Status` section when it finishes. Steps share nothing else, so anything a later step needs must be recorded here.

## Goal

Create an empty, building, testing React Native library package `@cloudbeds/payment-sdk-react-native` at `repos/payment-sdk-workspaces/packages/payment-sdk-react-native`, wired into the monorepo (turbo, root scripts, `./psw`, commitlint, docs), on branch `feat/PAYM-17456-rn-package-scaffold`, ending in a draft PR against `main`.

It does **not** integrate `@cloudbeds/payment-sdk`. That waits for the core/web split (Confluence Step 1). Wylan Swets will build the RN implementation out of this package.

## Source context

- Epic: PAYM-17456 "[Groundwork] React Native Payments SDK Port" (owner Wylan Swets)
- Confluence: [Payment SDK React Native Implementation](https://cloudbeds.atlassian.net/wiki/spaces/PAYM/pages/4736614401/Payment+SDK+React+Native+Implementation), [Step 1](https://cloudbeds.atlassian.net/wiki/spaces/PAYM/pages/4738351118), [Step 2 (JWT)](https://cloudbeds.atlassian.net/wiki/spaces/PAYM/pages/4743200793), [Step 3 (RN + Terminal)](https://cloudbeds.atlassian.net/wiki/spaces/PAYM/pages/4738351126). Step 3 Phase 3.1 is "Scaffold the package".
- First consumer: `cloudbeds/mobile`, bare React Native 0.77.3 (not Expo), React 18.3.1, old architecture, Hermes, `@react-native-community/cli` 15.1.3, `@react-native/{babel-preset,metro-config,typescript-config}` 0.77.3, jest 29, TypeScript 5.8.
- Repo template: `templates/new-child-package/` (PR #198). Registration points for a new package: `turbo.json`, root `package.json` scripts, `psw`, `commitlint.config.js` `scope-enum` (CI-enforced), root `README.md` "Included packages", `CLAUDE.md` package list + abbreviation table.

## Decisions (already made, do not reopen)

| Decision | Value | Why |
|---|---|---|
| Package dir / name | `packages/payment-sdk-react-native` / `@cloudbeds/payment-sdk-react-native` | Matches Confluence naming |
| Version | `0.0.1` | Scaffold |
| Acronym / commitlint scope | `rn` | Short, unused in `scope-enum` |
| Branch | `feat/PAYM-17456-rn-package-scaffold` off `main` | `.claude/base-branches.txt`: payment-sdk-workspaces uses `main` |
| RN target | devDeps pinned `react-native@0.77.3`, `react@18.3.1`; peer `react-native >=0.77.0`, `react >=18.3.1` | Match the mobile app; React 18.3.1 is already hoisted in the monorepo |
| Build | `react-native-builder-bob` (`commonjs`, `module`, `typescript` targets) to `lib/` | Metro needs module/source output, not the template's webpack UMD bundle |
| Tests | jest 29 with `preset: 'react-native'` + `@testing-library/react-native` | RN preset requires jest 29; pay-by-link is already on 29 |
| TypeScript | `^5.8` extending `@react-native/typescript-config` | RN 0.77 types need TS 5 |
| Example app | None | Machine has no CocoaPods/Android SDK; Metro is exercised by a `react-native bundle` smoke test instead |
| Brownfield (XCFramework/AAR) | Out of scope | Applies to an RN app shell, needs RN >= 0.78 |
| Publish workflow | Out of scope | Template step 10; add when the package has something to publish |
| End state | Push + **draft** PR via `/create-pr` | Confirmed with Andrew |
| Commit scopes | Steps 1-5 commit scope-less (`feat: ...`); step 6 registers `rn` and commits `feat(rn): ...` | commitlint `scope-enum` rejects `rn` until registered; scope is optional |

## Target package spec

Root `workspaces` is the glob `packages/*`, so the package is a workspace member as soon as the directory exists. No edit to `workspaces` is expected.

### `package.json`

```json
{
  "name": "@cloudbeds/payment-sdk-react-native",
  "version": "0.0.1",
  "description": "React Native implementation of the Cloudbeds Payment SDK (scaffold, not yet wired to @cloudbeds/payment-sdk)",
  "main": "./lib/commonjs/index.js",
  "module": "./lib/module/index.js",
  "types": "./lib/typescript/src/index.d.ts",
  "react-native": "./src/index.ts",
  "source": "./src/index.ts",
  "exports": {
    ".": {
      "types": "./lib/typescript/src/index.d.ts",
      "react-native": "./src/index.ts",
      "import": "./lib/module/index.js",
      "require": "./lib/commonjs/index.js",
      "default": "./lib/commonjs/index.js"
    },
    "./package.json": "./package.json"
  },
  "files": ["lib", "src", "!**/__tests__", "!**/__mocks__"],
  "repository": {
    "type": "git",
    "url": "git+https://github.com/cloudbeds/payment-sdk-workspaces.git",
    "directory": "packages/payment-sdk-react-native"
  },
  "keywords": ["react-native", "payments", "cloudbeds"],
  "license": "ISC",
  "author": "andrew.faulkner@cloudbeds.com",
  "homepage": "https://github.com/cloudbeds/payment-sdk-workspaces",
  "scripts": {
    "build": "npm run clean && bob build",
    "clean": "rimraf lib .smoke",
    "lint": "eslint --fix --ext js,ts,tsx src/",
    "lint:check": "eslint --max-warnings 5 --ext js,ts,tsx src/",
    "lint:fix": "eslint --fix --ext js,ts,tsx src/",
    "lint:ts": "tsc --noEmit -p tsconfig.json",
    "lint:staged": "lint-staged --allow-empty",
    "prettier": "prettier ./src/**/*.{ts,tsx,js,jsx} ./src/*.{ts,tsx,js,jsx} --no-error-on-unmatched-pattern --write",
    "prettier:check": "prettier **/*.{ts,tsx,js,jsx} ./src/*.{ts,tsx,js,jsx} --no-error-on-unmatched-pattern --check",
    "test": "jest",
    "test:ci": "jest --coverage --verbose",
    "bundle:smoke": "react-native bundle --platform ios --dev false --entry-file src/index.ts --bundle-output ./.smoke/index.ios.bundle --assets-dest ./.smoke --reset-cache && react-native bundle --platform android --dev false --entry-file src/index.ts --bundle-output ./.smoke/index.android.bundle --assets-dest ./.smoke --reset-cache"
  },
  "peerDependencies": {
    "react": ">=18.3.1",
    "react-native": ">=0.77.0"
  },
  "devDependencies": {
    "@babel/core": "^7.25.2",
    "@babel/preset-env": "^7.25.3",
    "@babel/runtime": "^7.25.0",
    "@cloudbeds/eslint-config": "^2.5.0",
    "@react-native-community/cli": "15.1.3",
    "@react-native/babel-preset": "0.77.3",
    "@react-native/metro-config": "0.77.3",
    "@react-native/typescript-config": "0.77.3",
    "@testing-library/react-native": "^13.2.0",
    "@types/jest": "^29.5.14",
    "@types/react": "^18.3.12",
    "@types/react-test-renderer": "^18.3.0",
    "@typescript-eslint/eslint-plugin": "^5.56.0",
    "eslint": "^8.36.0",
    "eslint-plugin-no-comments": "^1.1.10",
    "jest": "^29.7.0",
    "lint-staged": "^15.2.10",
    "prettier": "^3.3.3",
    "react": "18.3.1",
    "react-native": "0.77.3",
    "react-native-builder-bob": "^0.43.0",
    "react-test-renderer": "18.3.1",
    "rimraf": "^6.0.1",
    "typescript": "^5.8.3"
  },
  "react-native-builder-bob": {
    "source": "src",
    "output": "lib",
    "targets": ["commonjs", "module", ["typescript", { "project": "tsconfig.build.json" }]]
  },
  "lint-staged": {
    "*.{js,jsx,ts,tsx}": ["prettier --write", "npm run lint:fix"]
  },
  "publishConfig": {
    "registry": "https://npm.pkg.github.com"
  }
}
```

The `bundle:smoke` script is added in step 5; steps 2-4 may omit it. If `bob build` emits the `.d.ts` somewhere other than `lib/typescript/src/index.d.ts`, change `types` and `exports["."].types` to the real path rather than moving output.

### `babel.config.js`

```js
module.exports = {
  presets: ['module:@react-native/babel-preset'],
};
```

### `metro.config.js`

```js
const path = require('path');
const { getDefaultConfig, mergeConfig } = require('@react-native/metro-config');

const projectRoot = __dirname;
const workspaceRoot = path.resolve(projectRoot, '../..');

const config = {
  watchFolders: [workspaceRoot],
  resolver: {
    nodeModulesPaths: [
      path.resolve(projectRoot, 'node_modules'),
      path.resolve(workspaceRoot, 'node_modules'),
    ],
  },
};

module.exports = mergeConfig(getDefaultConfig(projectRoot), config);
```

### `tsconfig.json`

```json
{
  "extends": "@react-native/typescript-config/tsconfig.json",
  "compilerOptions": {
    "rootDir": ".",
    "outDir": "lib/typescript",
    "declaration": true,
    "jsx": "react-jsx",
    "strict": true,
    "skipLibCheck": true,
    "types": ["jest"]
  },
  "include": ["src"],
  "exclude": ["lib", "node_modules"]
}
```

Do not extend the repo root `tsconfig.json`; its `include: packages/**/*` and web `paths` do not apply here.

### `tsconfig.build.json`

```json
{
  "extends": "./tsconfig.json",
  "exclude": ["lib", "node_modules", "src/**/__tests__/**", "src/**/__mocks__/**"]
}
```

### `tsconfig.eslint.json`

```json
{
  "extends": "./tsconfig.json",
  "include": ["./src/**/*"]
}
```

### `.eslintrc.js` (same shape as `packages/frontend-logger/.eslintrc.js`)

```js
module.exports = {
  extends: '../../.eslintrc',
  parserOptions: {
    tsconfigRootDir: __dirname,
    project: './tsconfig.eslint.json',
  },
  rules: {
    'jest/consistent-test-it': ['error', { fn: 'it', withinDescribe: 'it' }],
  },
};
```

### `jest.config.js`

```js
module.exports = {
  preset: 'react-native',
  testMatch: ['<rootDir>/src/**/__tests__/**/*.spec.{ts,tsx}'],
  testPathIgnorePatterns: ['<rootDir>/lib/', '<rootDir>/node_modules/'],
};
```

### `src/index.ts`

```ts
export { PaymentSdkPlaceholder } from './PaymentSdkPlaceholder';
export const PAYMENT_SDK_RN_VERSION = '0.0.1';
```

### `src/PaymentSdkPlaceholder.tsx`

```tsx
import React from 'react';
import { Text, View } from 'react-native';

export const PLACEHOLDER_TEXT =
  'Payment SDK React Native - not yet wired to @cloudbeds/payment-sdk';

export const PaymentSdkPlaceholder = () => (
  <View testID="payment-sdk-placeholder">
    <Text>{PLACEHOLDER_TEXT}</Text>
  </View>
);
```

### `src/__tests__/index.spec.tsx` (step 4)

```tsx
import React from 'react';
import { render, screen } from '@testing-library/react-native';

import { PAYMENT_SDK_RN_VERSION, PaymentSdkPlaceholder } from '../index';
import { PLACEHOLDER_TEXT } from '../PaymentSdkPlaceholder';
import pkg from '../../package.json';

describe('payment-sdk-react-native scaffold', () => {
  it('renders the placeholder', () => {
    render(<PaymentSdkPlaceholder />);
    expect(screen.getByText(PLACEHOLDER_TEXT)).toBeTruthy();
  });

  it('exports the package version', () => {
    expect(PAYMENT_SDK_RN_VERSION).toBe(pkg.version);
  });
});
```

(`resolveJsonModule` is on in `@react-native/typescript-config`; if the import of `package.json` trips lint or tsc, read the version with `require` inside the test instead.)

### `.gitignore` additions

`lib/`, `.smoke/`, `coverage/` (template already has `node_modules`, `/dist`, `.DS_Store`, `/.idea/`, `npm-debug.log*`, `coverage`).

### Files to delete from the template copy

`webpack.config.js`, `webpack.build.js`, `.eslintrc` (replaced by `.eslintrc.js`).

## Root registration spec (step 6)

Root `package.json` scripts, each `turbo run @cloudbeds/payment-sdk-react-native#<task>`:
`build:payment-sdk-react-native`, `lint:payment-sdk-react-native`, `lint:fix:payment-sdk-react-native`, `lint:ts:payment-sdk-react-native`, `test:payment-sdk-react-native`, `test:ci:payment-sdk-react-native`, `bundle:smoke:payment-sdk-react-native`.

`turbo.json`, new block after the `@cloudbeds/card-reader#*` entries:

```json
    "@cloudbeds/payment-sdk-react-native#build": { "dependsOn": [], "outputs": ["lib/**"] },
    "@cloudbeds/payment-sdk-react-native#lint": { "dependsOn": [] },
    "@cloudbeds/payment-sdk-react-native#lint:fix": { "dependsOn": [] },
    "@cloudbeds/payment-sdk-react-native#lint:ts": { "dependsOn": [] },
    "@cloudbeds/payment-sdk-react-native#lint:staged": { "dependsOn": [] },
    "@cloudbeds/payment-sdk-react-native#test": { "dependsOn": [] },
    "@cloudbeds/payment-sdk-react-native#test:ci": { "dependsOn": [] },
    "@cloudbeds/payment-sdk-react-native#bundle:smoke": { "dependsOn": [], "cache": false, "outputs": [".smoke/**"] },
```

`psw`: new `elif` branches, placed after the `pblbld` branch, following the existing alias style:

| Canonical | Aliases | Runs |
|---|---|---|
| `rnbld` | `build-rn`, `rn-build`, `bldrn`, `rn-bld`, `bld-rn` | `npm run build:payment-sdk-react-native` |
| `rntest` | `test-rn`, `rn-test` | `npm run test:payment-sdk-react-native` |
| `rnsmoke` | `smoke-rn`, `rn-smoke` | `npm run bundle:smoke:payment-sdk-react-native` |

Add three rows to the help table's build section, keeping column widths aligned with the existing rows.

`commitlint.config.js`: add `'rn'` to `scope-enum`.

Root `README.md` "Included packages": `- **@cloudbeds/payment-sdk-react-native** [rn]` with sub-bullet "React Native implementation of the Payment SDK (scaffold; not yet wired to payment-sdk)".

`CLAUDE.md`: add the package to the Packages list and `rn` to the Package Abbreviation Reference table.

## Out of scope (state in the PR body)

- Integration with `@cloudbeds/payment-sdk` (blocked on the core/web split)
- Example / dev app
- Publish workflow in `.github/workflows/`
- Brownfield packaging (XCFramework/AAR) for native host apps
- Native module code (`android/`, `ios/`)

## Status log

Chain steps append `## Status - YYYY-MM-DD - step N: <name>` sections below.

## Status - 2026-09-03 - step 1: branch and template copy

**Done**

- Preconditions held: `git status --porcelain` showed only the untracked `.secrets.act`; `./cb branches` reported payment-sdk-workspaces on `main` (only other non-default repo: gx-whistle-guest on `feat/bump-payment-sdk-to-5.9.11`). No local or remote `feat/PAYM-17456*` branch existed.
- Branch `feat/PAYM-17456-rn-package-scaffold` created off `origin/main` at `2c56c396` (fetch + ff pull were no-ops, main was current).
- Copied `templates/new-child-package` to `packages/payment-sdk-react-native`; replaced all `PACKAGE-NAME` occurrences (grep returns nothing). `INSERT_NEW_PACKAGE_NAME` in `webpack.config.js` left for step 2 to delete.
- CODEOWNERS: `@andrew-s-faulkner`, `@rbilash`, `@WylanSwetsCB`. Handle resolved via `gh api search/users` (three "Wylan Swets" accounts: `WylanSwetsCB`, `wylanswets`, `wylan-avorio`); only `WylanSwetsCB` is a `cloudbeds` org member (`orgs/cloudbeds/members/WylanSwetsCB` -> 204). He has no commits in `cloudbeds/mobile` on `StripeReaderProvider.tsx` or in the last 100 commits, so the file-history route was a dead end.
- Replaced template `.eslintrc` with the plan doc's `.eslintrc.js`; replaced `tsconfig.eslint.json` with the plan doc version (drops the `__tests___` typo exclude).
- Rewrote `README.md`: scaffold-only description, epic + four Confluence links, Development section with the `npm run <script> -w @cloudbeds/payment-sdk-react-native` form. Steps 5/6 add the smoke test and `./psw` aliases.
- Commit `18e5ed93` `feat: scaffold payment-sdk-react-native from package template` (15 files). Husky pre-commit (lint-staged: prettier + eslint --fix on 6 files) and commit-msg (commitlint) both passed; `--no-verify` not used.

**Files committed** (all under `packages/payment-sdk-react-native/`): `.eslintignore`, `.eslintrc.js`, `.gitignore`, `.prettierignore`, `.prettierrc`, `CODEOWNERS`, `README.md`, `jest.config.js`, `package.json`, `src/__tests__/index.spec.ts`, `src/index.ts`, `tsconfig.eslint.json`, `tsconfig.json`, `webpack.build.js`, `webpack.config.js`.

**Notes for later steps**

- `package.json` is still the raw template (version `0.0.2`, `ADD DESCRIPTION HERE`, webpack/ts-jest deps). Step 2 replaces it wholesale per the spec above; the spec's `0.0.1` version is intentional.
- **Pre-commit hook race.** `.husky/pre-commit` runs `npm run lint:staged` -> `turbo run lint:staged`, which launches lint-staged in every package concurrently. lint-staged's config discovery makes every instance pick up the same staged files, and the parallel `git stash`/`git add` calls collide with "lint-staged failed due to a git error". Failed twice; a single instance run from the package dir passes. Workaround that keeps the hooks on: prefix commits with `TURBO_CONCURRENCY=1` (turbo 2.6.1 honours it). Every later step should commit as `TURBO_CONCURRENCY=1 git commit ...`. Consider a follow-up (not this ticket) to set `"lint:staged": { "cache": false }` and run it serially in `turbo.json`.
- `./psw paf` reformats three pre-existing files under `packages/payment-tokenization/demo/` (`A11yWidget.tsx`, `App.tsx`, `contrastAudit.ts`). They were restored with `git checkout --` and not committed; expect the same drift after any `paf` run and do not commit it.
- `stash@{0}` (`WIP on main: 2c56c396`, act setup files from 00:01 today) predates this run and is Andrew's; leave it.
- Wylan's handle is confirmed as `@WylanSwetsCB`, use it in the PR body / reviewer list in step 7.

## Status - 2026-09-03 - step 2: RN library setup and install

**Done**

- Branch confirmed `feat/PAYM-17456-rn-package-scaffold`, tree clean at start.
- Deleted `webpack.config.js`, `webpack.build.js`, `src/__tests__/index.spec.ts` (and the now-empty `src/__tests__/`).
- Wrote `package.json` (without `bundle:smoke`; step 5 adds it), `babel.config.js`, `metro.config.js`, `tsconfig.json`, `tsconfig.build.json`, `jest.config.js`, `src/index.ts`, `src/PaymentSdkPlaceholder.tsx` per the Target package spec. `.eslintrc.js` and `tsconfig.eslint.json` were already in place from step 1.
- `.gitignore`: added `lib/` and `.smoke/`. The template's existing bare `coverage` line already covers `coverage/`, so no second coverage entry was added.
- `npm install` from the repo root (no `--legacy-peer-deps`, no `--force`): "added 440 packages, changed 101 packages in 13s". **No peer conflicts reported, no pins needed.** Root `workspaces` untouched.
- `./psw paf` run; it again reformatted the three pre-existing `packages/payment-tokenization/demo/` files (`A11yWidget.tsx`, `App.tsx`, `contrastAudit.ts`), restored with `git checkout --` and not committed. It reported the new package's `.eslintrc.js`, `babel.config.js`, `jest.config.js`, `metro.config.js` as unchanged.
- Commit `7b0bbb81` `feat: convert payment-sdk-react-native to a React Native library package` (13 files: 12 under the package + `package-lock.json`). Husky pre-commit and commit-msg both passed with `TURBO_CONCURRENCY=1 git commit`; `--no-verify` not used.

**Verified**

- `node -p "require(require.resolve('react-native/package.json', {paths:['packages/payment-sdk-react-native']})).version"` -> `0.77.3`.
- `npm explain react` shows a single `react@18.3.1` at `node_modules/react` (hoisted). `find` for `node_modules/react/package.json` returns only the root copy; no nested React.
- `npm query .workspace --json | jq -r '.[].name'` lists `@cloudbeds/payment-sdk-react-native` (8 workspaces total).
- Informational, ahead of steps 3/4: `npx tsc --noEmit -p tsconfig.json` exit 0 and `npx eslint --max-warnings 5 --ext js,ts,tsx src/` exit 0 inside the package.

**Resolved versions inside `packages/payment-sdk-react-native`** (via `require.resolve` from the package dir)

| Package | Resolved |
|---|---|
| `react-native` | 0.77.3 |
| `react` | 18.3.1 (hoisted) |
| `react-test-renderer` | 18.3.1 |
| `jest` | 29.7.0 (hoisted) |
| `typescript` | 5.9.3 (hoisted, satisfies `^5.8.3`) |
| `react-native-builder-bob` | 0.43.0 |
| `@react-native/babel-preset` / `metro-config` / `typescript-config` | 0.77.3 |
| `@react-native-community/cli` | 15.1.3 |
| `@testing-library/react-native` | 13.3.3 |
| `@types/jest` | 29.5.14 (package-local `node_modules/@types/jest`; root has a different major) |
| `@types/react` | 18.3.27 (hoisted) |

Package-local `node_modules/` holds only `@types/jest`, `ansi-styles`, `pretty-format`, `react-is`; everything else is hoisted.

**Notes for later steps**

- lint-staged's `eslint --fix` removed the `import React from 'react';` line from `src/PaymentSdkPlaceholder.tsx` at commit time (repo eslint config treats it as unused under the automatic JSX runtime). The committed file starts at `import { Text, View } from 'react-native';`. This is correct for `jsx: react-jsx` and the RN babel preset; tsc and eslint pass. Expect the same on step 4's `src/__tests__/index.spec.tsx` - do not fight it.
- `package-lock.json` grew from 1,100,384 to 1,350,027 bytes; git shows it as `Bin` in `--stat` (size, not an attribute problem).
- `TURBO_CONCURRENCY=1` workaround from step 1 worked first time; keep using it.
- `npm install` is blocked in the Bash sandbox by the workspace guardrail hook and must run with the sandbox disabled.
- `bundle:smoke` is still absent from `package.json` scripts (step 5).

## Status - 2026-09-03 - step 3: build, typecheck, lint

**Done**

- Branch confirmed `feat/PAYM-17456-rn-package-scaffold`, tree clean at start (HEAD `7b0bbb81`).
- `npm run build -w @cloudbeds/payment-sdk-react-native` exit 0. bob compiled 2 files for each of `commonjs`, `module`, `typescript`. Output `.d.ts` landed at `lib/typescript/src/index.d.ts`, which is exactly what `types` and `exports["."].types` already say, so `package.json` was **not** changed.
- `npm run lint:ts -w @cloudbeds/payment-sdk-react-native` exit 0. No `tsconfig.json` change needed; `@react-native/typescript-config` coexists with `types: ["jest"]` and `jsx: react-jsx`.
- `npm run lint:check -w @cloudbeds/payment-sdk-react-native` exit 0 with the shared `@cloudbeds/eslint-config`. No code fixes, no per-file rule disables.
- `npm pack --dry-run -w @cloudbeds/payment-sdk-react-native` lists 17 files: `README.md`, `package.json`, 13 files under `lib/`, `src/index.ts`, `src/PaymentSdkPlaceholder.tsx`. Nothing under `__tests__` or `__mocks__` (none exist yet; step 4 adds `src/__tests__/` and the `files` negations already exclude it).
- `git status --porcelain packages/payment-sdk-react-native` is empty after the build; `.gitignore` line 7 `lib/` is effective.
- `./psw paf` run. It reformatted only the three pre-existing `packages/payment-tokenization/demo/` files (`A11yWidget.tsx`, `App.tsx`, `contrastAudit.ts`), restored with `git checkout --` and not committed, same as steps 1 and 2. No file in the package changed.
- **No commit made**: nothing in the package changed across steps 1-7 of this task, so there was no `feat: build payment-sdk-react-native with react-native-builder-bob` commit. HEAD remains `7b0bbb81`.

**`lib/` tree** (`find packages/payment-sdk-react-native/lib -type f`)

```
packages/payment-sdk-react-native/lib/module/PaymentSdkPlaceholder.js.map
packages/payment-sdk-react-native/lib/module/index.js
packages/payment-sdk-react-native/lib/module/PaymentSdkPlaceholder.js
packages/payment-sdk-react-native/lib/module/index.js.map
packages/payment-sdk-react-native/lib/commonjs/PaymentSdkPlaceholder.js.map
packages/payment-sdk-react-native/lib/commonjs/index.js
packages/payment-sdk-react-native/lib/commonjs/PaymentSdkPlaceholder.js
packages/payment-sdk-react-native/lib/commonjs/package.json
packages/payment-sdk-react-native/lib/commonjs/index.js.map
packages/payment-sdk-react-native/lib/typescript/src/PaymentSdkPlaceholder.d.ts.map
packages/payment-sdk-react-native/lib/typescript/src/index.d.ts
packages/payment-sdk-react-native/lib/typescript/src/index.d.ts.map
packages/payment-sdk-react-native/lib/typescript/src/PaymentSdkPlaceholder.d.ts
```

**Final `types` path:** `./lib/typescript/src/index.d.ts` (unchanged, also used by `exports["."].types`).

**Notes for later steps**

- bob 0.43 prints three non-fatal warnings on every build because the plan's `exports` block uses `import`/`require` conditions while bob's `esm` option is off: (1) `exports['.'].types` should be split into `exports['.'].import.types` / `exports['.'].require.types`; (2) `exports['.'].import` is set but esm is disabled; (3) same for `exports['.'].require`. Build still exits 0 and the `.d.ts` path is correct. Left as-is because the exports shape is a plan-doc decision and the task only allowed a path fix. Worth a line in the PR body (step 7) or a follow-up: either enable `esm: true` on the module target (bob then emits `.mjs`-style output and `package.json` type markers) or collapse `exports["."]` to `types` + `react-native` + `default`.
- `./psw paf` also reformats the freshly built `lib/**/*.js` files because the package `.prettierignore` (template: `*-lock.json`, `dist`, `.github`, `.husky`) does not list `lib`. Harmless since `lib/` is gitignored, but adding `lib` to `.prettierignore` would quiet it. Not done here to avoid an unrelated change.
- `npm pack` needs the sandbox disabled: it writes to `~/.npm/_cacache` and fails with `EPERM` inside the Bash sandbox (same class of block as `npm install` in step 2).

## Status - 2026-09-03 - step 4: first test and pipeline pickup

**Done**

- Branch confirmed `feat/PAYM-17456-rn-package-scaffold`, tree clean at start (HEAD `7b0bbb81`).
- Created `src/__tests__/index.spec.tsx` per the spec. Written without `import React from 'react'` (step 2 noted eslint --fix strips it under the automatic JSX runtime; tsc, eslint, and jest all accept the file without it). `import pkg from '../../package.json'` works as-is under `resolveJsonModule`; the `require` fallback was not needed.
- `jest.config.js` **unchanged**. The `react-native` preset transformed everything on the first run; no `transformIgnorePatterns` entry was needed.
- `./psw paf` reformatted only the same three pre-existing `packages/payment-tokenization/demo/` files as steps 1-3; restored with `git checkout --`, not committed. No change to any file in the package.
- Commit `15aa66b0` `test: add smoke test for payment-sdk-react-native placeholder` (1 file, 16 insertions). Husky pre-commit (`TURBO_CONCURRENCY=1`, 8 lint:staged tasks successful) and commit-msg passed; `--no-verify` not used. Tree clean after commit.

**Verified**

- `npm run test -w @cloudbeds/payment-sdk-react-native` exit 0:

  ```
  PASS src/__tests__/index.spec.tsx
    payment-sdk-react-native scaffold
      ✓ renders the placeholder (415 ms)
      ✓ exports the package version
  Test Suites: 1 passed, 1 total
  Tests:       2 passed, 2 total
  Time:        1.181 s
  ```

- `npx turbo run test --filter=@cloudbeds/payment-sdk-react-native --force` exit 0: `Tasks: 1 successful, 1 total`, same 2/2 jest result inside the task.
- `npm run test` from the repo root (same as CI) exit 0. Turbo reported `Running test in 8 packages` and the summary `Tasks: 8 successful, 8 total / Cached: 1 cached, 8 total / Time: 1m8.653s`. Executed tasks:

  ```
  @cloudbeds/card-reader:test
  @cloudbeds/feature-flag-manager-payments:test
  @cloudbeds/frontend-logger:test
  @cloudbeds/payment-element-webcomponent:test
  @cloudbeds/payment-sdk-react-native:test      <- PASS, Tests: 2 passed, 2 total
  @cloudbeds/payment-sdk:test
  @cloudbeds/payment-tokenization:test
  pay-by-link:test
  ```

- `npm run lint:check -w @cloudbeds/payment-sdk-react-native` exit 0 with the test file present (`tsconfig.eslint.json` includes `src/**/*`, so it was linted). `npm run lint:ts -w @cloudbeds/payment-sdk-react-native` also exit 0.

**Notes for later steps**

- **Sandbox gotcha, not a code problem.** Under turbo, jest fails with `EPERM: operation not permitted, open '/private/tmp/jest_dy/haste-map-...'` when run inside the Claude Bash sandbox. Turbo's strict env mode drops `TMPDIR`, so jest-haste-map falls back to `/tmp`, which the sandbox blocks. The direct `npm run test -w` call passes because it inherits the sandbox TMPDIR. Both turbo runs above were executed with the sandbox disabled and passed. CI is unaffected. If a later step sees this error under turbo, disable the sandbox for that command rather than touching jest config.
- The pre-existing `pay-by-link:test` task was the one turbo cache hit in the root run; the RN task ran fresh.
- Step 5 adds `bundle:smoke` to `package.json` scripts; nothing here depends on it.

## Status - 2026-09-03 - step 5: Metro bundle smoke test

**Done**

- Branch confirmed `feat/PAYM-17456-rn-package-scaffold`, tree clean at start (HEAD `15aa66b0`).
- Added `bundle:smoke` to `packages/payment-sdk-react-native/package.json` scripts, verbatim from the Target package spec (iOS bundle, then Android bundle, both into `./.smoke/`, `--reset-cache` on each). Only that one line changed in `package.json`.
- `.smoke/` was already in the package `.gitignore` (line 8, from step 2) and already in the `clean` script (`rimraf lib .smoke`); neither needed a change. `git check-ignore -v` confirms the rule matches `.smoke/index.ios.bundle`, and `npm run clean -w @cloudbeds/payment-sdk-react-native` removes the directory.
- Added a "Metro smoke test" section to the package `README.md`: what `npm run bundle:smoke` runs, what it proves (monorepo-aware `metro.config.js`, resolution of `react-native` / `react` / `@babel/runtime` from the hoisted root `node_modules`), the manual `wc -c` / `grep -c` check, and the FSEvents/`EMFILE` note below.
- **`metro.config.js` unchanged.** No `resolver.nodeModulesPaths` or `watchFolders` fix was needed; Metro resolved everything from the hoisted root `node_modules` on the first successful run.
- `./psw paf` reformatted only the three pre-existing `packages/payment-tokenization/demo/` files (`A11yWidget.tsx`, `App.tsx`, `contrastAudit.ts`), restored with `git checkout --`, not committed, same as steps 1-4. No `.smoke/` file appeared in `git status --porcelain`.
- Commit `689b7c21` `chore: add Metro bundle smoke test for payment-sdk-react-native` (2 files: `README.md` +32, `package.json` +2/-1). Husky pre-commit (`TURBO_CONCURRENCY=1`, 8 lint:staged tasks successful) and commit-msg passed; `--no-verify` not used. Tree clean after commit.

**Verified** (`npm run bundle:smoke` from `packages/payment-sdk-react-native/`, exit 0, Metro v0.81.5, both bundles reported "Done writing bundle output")

| Check | Result |
|---|---|
| `wc -c .smoke/index.ios.bundle` | 899007 bytes (> 10 KB) |
| `wc -c .smoke/index.android.bundle` | 906520 bytes (> 10 KB) |
| `grep -c 'not yet wired to @cloudbeds/payment-sdk' .smoke/index.ios.bundle` | 1 |
| `grep -c 'not yet wired to @cloudbeds/payment-sdk' .smoke/index.android.bundle` | 1 |
| `git status --porcelain` shows `.smoke/` files | none |

The bundles are ~900 KB because `src/PaymentSdkPlaceholder.tsx` imports `react-native`, so the RN runtime is pulled in. That is expected for a `react-native bundle` of a library entry and is exactly what proves the resolution works.

**Notes for later steps**

- **Sandbox gotcha, not a code problem** (same class as step 4's jest `/tmp` issue). The first `bundle:smoke` run inside the Claude Bash sandbox died with `Error: EMFILE: too many open files, watch` from `FSWatcher._handle.onchange`. Root cause traced through the code: the RN CLI's `buildBundle` constructs `new Server(config)` with no `watch` option, and metro's `createFileMap.js` line 64 then defaults `watch` to `!ci.isCI`, so a local one-shot bundle still starts a file watcher over `projectRoot` + `watchFolders` (the whole workspace). On darwin metro-file-map picks `NativeWatcher` (`fs.watch` recursive, FSEvents-backed); the sandbox denies FSEvents so libuv falls back to per-directory kqueue watchers across ~12k `node_modules` directories and hits `EMFILE`. `ulimit -n` was 1048576, so it is not a shell fd limit. Watchman is not installed on this machine. The identical command with the sandbox disabled passed first time, so no `metro.config.js` change is warranted; `watch` is a `Server` option, not a config key, so there is no config-level knob anyway. Workarounds if it recurs in an agent: run with the sandbox disabled, or `CI=1 npm run bundle:smoke` (makes `ci.isCI` true and skips the watcher). CI is unaffected.
- Step 6 registers the root `bundle:smoke:payment-sdk-react-native` script, the `turbo.json` task (`"cache": false`, `outputs: [".smoke/**"]`), and the `./psw rnsmoke` alias per the Root registration spec. Under turbo, expect the same sandbox caveat plus turbo's strict-env `TMPDIR` drop from step 4; run turbo-driven smoke tests with the sandbox disabled.
- Worth a line in the PR body (step 7): the smoke test is the RN-side build verification in place of an example app, per the Decisions table.

## Status - 2026-09-03 - step 6: root registration

**Done**

- Branch confirmed `feat/PAYM-17456-rn-package-scaffold`, tree clean at start (HEAD `689b7c21`).
- **Root `workspaces` untouched.** `npm query .workspace --json | jq -r '.[].name'` already listed `@cloudbeds/payment-sdk-react-native` (8 workspaces; the `packages/*` glob covers it), so no `workspaces` edit and no `npm install`; `package-lock.json` unchanged.
- Root `package.json`: added the seven `turbo run @cloudbeds/payment-sdk-react-native#<task>` scripts, each placed directly after its `*:card-reader` / `lint:ts:payment-tokenization` neighbour: `build:payment-sdk-react-native`, `lint:payment-sdk-react-native`, `lint:fix:payment-sdk-react-native`, `lint:ts:payment-sdk-react-native`, `test:payment-sdk-react-native`, `test:ci:payment-sdk-react-native`, `bundle:smoke:payment-sdk-react-native`.
- `turbo.json`: the eight-line `@cloudbeds/payment-sdk-react-native#*` block from the Root registration spec, verbatim, after `@cloudbeds/card-reader#test:ci` and before the generic `build` task, one task per line with the blank-line separator preserved.
- `psw`: three new `elif` branches after `pblbld` (`rnbld` with `build-rn, rn-build, bldrn, rn-bld, bld-rn`; `rntest` with `test-rn, rn-test`; `rnsmoke` with `smoke-rn, rn-smoke`) in the neighbours' style, plus three help-table rows after `pblbld` with column widths computed from the `pblbld` row (every new row is the same length as the template row).
- `commitlint.config.js`: `'rn'` added to `scope-enum` after `'cr'` with a `// Payment SDK React Native` comment.
- Root `README.md`: `- **@cloudbeds/payment-sdk-react-native** [rn]` with the scaffold sub-bullet, after the `card-reader` entry. `CLAUDE.md`: package added to the Packages list (after `payment-element-webcomponent`) and `| rn | payment-sdk-react-native |` appended to the Package Abbreviation Reference table.
- `./psw paf` again reformatted only the three pre-existing `packages/payment-tokenization/demo/` files; restored with `git checkout --`, not committed (same as steps 1-5). None of the six edited files changed under prettier.
- Commit `c4288f42` `feat(rn): register payment-sdk-react-native in turbo, root scripts, psw, and docs` (6 files, +42). Husky pre-commit (`TURBO_CONCURRENCY=1`, 8 lint:staged tasks) and commit-msg both passed with the `rn` scope; `--no-verify` not used. Tree clean after commit.

**Files changed:** `package.json` (+7), `turbo.json` (+9), `psw` (+18), `commitlint.config.js` (+2), `README.md` (+2), `CLAUDE.md` (+4).

**Verified**

- `sh -n psw` exit 0. `./psw help | grep -E 'rnbld|rntest|rnsmoke'`:

  ```
    | rnbld   | build-rn, rn-build       | Build Payment SDK React Native package as standalone action        |
    | rntest  | test-rn, rn-test         | Run jest tests for Payment SDK React Native package                |
    | rnsmoke | smoke-rn, rn-smoke       | Metro bundle smoke test for Payment SDK React Native (iOS+Android) |
  ```

- `npx turbo run build --dry-run=json --filter=@cloudbeds/payment-sdk-react-native | jq '.tasks[].taskId'` -> `"@cloudbeds/payment-sdk-react-native#build"` (turbo 2.6.1).
- `echo 'feat(rn): test' | npx commitlint` exit 0.
- All seven entry points exit 0 from the repo root: `npm run build:payment-sdk-react-native` (2.1s), `npm run test:payment-sdk-react-native` (1.8s), `npm run lint:payment-sdk-react-native` (2.3s), `npm run lint:ts:payment-sdk-react-native` (0.8s), `./psw rnbld` (cache hit), `./psw rntest` (cache hit), `./psw rnsmoke` (20.7s, uncached as configured). All were run with the Bash sandbox disabled because of the turbo strict-env `TMPDIR` drop noted in steps 4 and 5.

**Notes for step 7**

- Every commit on the branch: `18e5ed93`, `7b0bbb81`, `15aa66b0`, `689b7c21`, `c4288f42`. Nothing pushed yet.
- The `rn` scope is now registered, so any follow-up commits on this branch can use `feat(rn): ...`.
- `bundle:smoke` was grouped with the `test:*` scripts in root `package.json` (after `test:ci:payment-sdk-react-native`) since there is no existing `bundle:*` group to sit beside.

## Status - 2026-09-03 - step 6 (re-run): root registration verified, no changes

**Done**

- Found step 6 already complete at run time: branch `feat/PAYM-17456-rn-package-scaffold`, HEAD `c4288f42` `feat(rn): register payment-sdk-react-native in turbo, root scripts, psw, and docs` (6 files, +42: `CLAUDE.md` +4, `README.md` +2, `commitlint.config.js` +2, `package.json` +7, `psw` +18, `turbo.json` +9), tree clean. No edits made and no new commit; nothing to do beyond re-verification.
- Root `workspaces` untouched; `npm query .workspace --json` still lists `@cloudbeds/payment-sdk-react-native`. `package-lock.json` unchanged.

**Re-verified (all exit 0)**

- `sh -n psw`; `./psw help | grep -E 'rnbld|rntest|rnsmoke'`:

  ```
    | rnbld   | build-rn, rn-build       | Build Payment SDK React Native package as standalone action        |
    | rntest  | test-rn, rn-test         | Run jest tests for Payment SDK React Native package                |
    | rnsmoke | smoke-rn, rn-smoke       | Metro bundle smoke test for Payment SDK React Native (iOS+Android) |
  ```

- `npx turbo run build --dry-run=json --filter=@cloudbeds/payment-sdk-react-native | jq '.tasks[].taskId'` -> `"@cloudbeds/payment-sdk-react-native#build"`.
- `echo 'feat(rn): test' | npx commitlint` exit 0.
- From the repo root, sandbox disabled (turbo strict-env `TMPDIR` drop): `npm run build:payment-sdk-react-native`, `npm run test:payment-sdk-react-native`, `npm run lint:payment-sdk-react-native`, `npm run lint:ts:payment-sdk-react-native`, `./psw rnbld`, `./psw rntest`, `./psw rnsmoke` all exit 0. `git status --porcelain` empty afterwards.

**Notes for step 7**

- Unchanged from the first step 6 section: five commits on the branch (`18e5ed93`, `7b0bbb81`, `15aa66b0`, `689b7c21`, `c4288f42`), nothing pushed yet, `rn` scope registered.

## Status - 2026-09-03 - step 7: CI parity, push, draft PR

**Done**

- Preconditions held: branch `feat/PAYM-17456-rn-package-scaffold`, `git status --porcelain` empty, `gh auth status` logged in as `andrew-s-faulkner`. `git log --oneline main..HEAD` shows five commits, not six: step 3 deliberately made no commit (see its status section), so no commit is missing.
- CI parity from the repo root in one bash call, `npm run lint:check && npm run test && npm run build`, exit 0. Run with the sandbox disabled because turbo's strict env drops `TMPDIR` (steps 4-6 note). No fixes were needed and no new commits were made.
- `git push -u origin feat/PAYM-17456-rn-package-scaffold`: new remote branch, upstream set.
- Draft PR created via `/create-pr` (`gh pr create --draft --base main --body-file ...`) with the required title. `gh pr view --json url,isDraft,baseRefName` -> `isDraft: true`, `baseRefName: main`. No Slack post, no reviewers requested.

**PR:** https://github.com/cloudbeds/payment-sdk-workspaces/pull/489

**Commits on the branch**

```
c4288f42 feat(rn): register payment-sdk-react-native in turbo, root scripts, psw, and docs
689b7c21 chore: add Metro bundle smoke test for payment-sdk-react-native
15aa66b0 test: add smoke test for payment-sdk-react-native placeholder
7b0bbb81 feat: convert payment-sdk-react-native to a React Native library package
18e5ed93 feat: scaffold payment-sdk-react-native from package template
```

**CI-parity output summary**

| Command | Turbo summary | RN task |
|---|---|---|
| `npm run lint:check` | Running in 8 packages; Tasks: 7 successful, 7 total; 0 cached; 8.2s | `payment-sdk-react-native:lint:check` cache miss, executed, passed |
| `npm run test` | Running in 8 packages; Tasks: 8 successful, 8 total; 8 cached; 202ms (FULL TURBO) | `payment-sdk-react-native:test` cache hit replay, `Tests: 2 passed, 2 total` |
| `npm run build` | Running in 8 packages; Tasks: 8 successful, 8 total; 1 cached; 33.1s | `payment-sdk-react-native:build` cache hit replay |

Because the test stage was fully cached, `npx turbo run test --filter=@cloudbeds/payment-sdk-react-native --force` was also run: `Test Suites: 1 passed, Tests: 2 passed, 2 total`, `Tasks: 1 successful`. `git status --porcelain` remained empty after all runs.

**For Andrew**

- Request reviewers (`@rbilash`, `@WylanSwetsCB`) and post to Slack when ready; neither was done here.
- CI on the PR also runs commitlint over the branch commits; all five already passed the local commit-msg hook.
- Follow-ups noted in earlier steps, not in this PR: bob `exports` warnings (`esm: true` or collapse `exports`), `lib` in the package `.prettierignore`, and the turbo `lint:staged` concurrency race in the pre-commit hook.

## Status - 2026-09-03 - post-chain: TypeScript pinned to 4.9.5

**Done (uncommitted, awaiting Andrew to stage)**

- Andrew asked for the RN package's TypeScript to match the rest of the monorepo. Every other package declares `^4.9.5` and resolves a nested 4.9.5; only the root declares `^5.1.6` (hoists 5.9.3).
- `@react-native/typescript-config` cannot be used under TS 4.9.5 (it sets `moduleResolution: bundler`, `customConditions`, `allowImportingTsExtensions`, `allowArbitraryExtensions`, `resolvePackageJsonImports`; tsc 4.9.5 rejects the config). Replaced the `extends` with an equivalent inline `tsconfig.json` (`moduleResolution: node`, `module: es2015`, `target: esnext`, `lib: [es2022]`, `jsx: react-jsx`, `isolatedModules`, `esModuleInterop`, `resolveJsonModule`, `skipLibCheck`, `strict`, plus the existing `rootDir` / `outDir` / `declaration` / `types: [jest]`).
- `package.json`: `typescript ^5.8.3` -> `^4.9.5`; removed `@react-native/typescript-config`. `npm install`: added 1, removed 1. `package-lock.json` updated. Package now resolves TS 4.9.5.
- Verified, all exit 0: `npm run lint:ts:payment-sdk-react-native`, `npm run lint:payment-sdk-react-native`, `npx turbo run build test --filter=@cloudbeds/payment-sdk-react-native --force` (bob wrote module / commonjs / typescript, jest 2/2), `CI=1 npm run bundle:smoke` (both bundles written). `lib/typescript/src/index.d.ts` still emitted at the path `types` points to.
- Files changed: `package-lock.json`, `packages/payment-sdk-react-native/package.json`, `packages/payment-sdk-react-native/tsconfig.json`. Not staged or committed (house rule: only commit what Andrew staged).
- PR #489 body updated to describe the TS 4.9.5 choice and link the follow-up.
- Follow-up ticket **PAYM-17569** "[PSW] Upgrade payment-sdk-workspaces monorepo to TypeScript 5" created, assigned to Andrew, Ready for Development, linked (Relates) to PAYM-17456. Acceptance criteria include restoring `@react-native/typescript-config` in the RN package.

## Status - 2026-09-04 - review feedback and PR state check

- Found on resume: commit `e5f21772` `fix(rn): address review feedback from Greptile and Unblocked` already on the branch and pushed (not made in this session). It moved `@babel/runtime` to `dependencies`, added `/packages/payment-sdk-react-native/ @andrew-s-faulkner @WylanSwetsCB` to the root `CODEOWNERS`, removed `src/__tests__/*` from the package `.eslintignore`, and inlined the tsconfig. PR #489 had also been marked ready (no longer draft). All 8 checks pass on the new head.
- Resolved the three review threads (Greptile x2, Unblocked x1) since the commit addressed each one.
- **The TypeScript 4.9.5 pin from the previous status section was never committed.** The branch is on `typescript ^5.8.3`; `stash@{0}` ("stash before switching to PR 486 branch") is empty. The local checkout is now on `fix/PAYM-17518-remove-cloudbeds-branding-from-pbl`, so no branch switch was made here.
- Fixed the mismatch on the text side instead: PR #489 body now says TS 5 with an inline tsconfig, and PAYM-17569's description says the RN package is the first TS 5 package rather than pinned to 4.9.5. PAYM-17569 stays valid as the repo-wide upgrade ticket.
- Open decision for Andrew: keep TS 5 in the RN package (current state, matches the mobile app) or redo the 4.9.5 pin on the branch. Both were verified to build and test earlier.
