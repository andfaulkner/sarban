# Plan: `./cb chain` file to scaffold `payment-sdk-react-native`

## Context

Wylan's RN plan (Confluence "Payment SDK React Native Implementation" + Steps 1-3, epic PAYM-17456) defines a three-package split: `payment-sdk` (core, no React), `payment-sdk-web`, and a new `payment-sdk-react-native`. Step 3, Phase 3.1 is "Scaffold the package". The payment-sdk integration is blocked on the core/web split, so today we only need an empty, building, testing RN package inside `repos/payment-sdk-workspaces` that Wylan can develop in.

The deliverable of this task is a `./cb chain` plan file at `docs/prompts/rn-package-scaffold-prompt.md`. The chain does the scaffolding work as a sequence of unattended background agents. This plan records the research findings and the exact chain design so writing the file is mechanical.

## Research findings that shape the chain

**Monorepo (payment-sdk-workspaces)**
- npm workspaces (`packageManager: npm@10.9.0`, `workspaces: ["packages/*"]`), Turborepo `^2.3.0`, Node `24.11.1` (`.nvmrc`), base branch `main`.
- New-package mechanism is `templates/new-child-package/` (copy + 11-step README checklist, PR #198). No generator. Template is webpack-UMD + ts-jest 27 + TS 4.9.5.
- turbo.json has generic `build` / `lint` / `lint:check` / `test` / `test:ci` tasks that fan out over every workspace with that script, plus optional per-package `pkg#task` entries. CI (`.github/workflows/on-push-or-pull-request-to-main.yml`) has no matrix; it runs `npm run lint:check`, `npm run test`, `npm run build` at root. So a new package is covered by CI as soon as it exists with those scripts.
- `./psw` (repo root) is a hardcoded `if/elif` alias dispatcher with a hand-drawn help table. Each package gets `<acr>bld` style aliases delegating to root `npm run build:<pkg>` scripts.
- Registration points for a new package: `turbo.json`, root `package.json` scripts, `psw`, `commitlint.config.js` `scope-enum` (CI-enforced), root `README.md` "Included packages", `CLAUDE.md` package list + abbreviation table.
- Hoisted versions today: react 18.3.1, @types/react 18.3.x, typescript 5.9.3, jest 29.7.0 (pay-by-link already on jest 29).
- Husky: `commit-msg` runs commitlint (scope optional, so scope-less commits pass until `rn` is registered); `pre-commit` runs `turbo run lint:staged` + `yalc check`.

**First consumer (cloudbeds/mobile)**
- Bare React Native 0.77.3 (not Expo), React 18.3.1, old architecture, Hermes, `@react-native-community/cli` 15.1.3, `@react-native/{babel-preset,metro-config,typescript-config}` 0.77.3, jest 29, TS 5.8. `.npmrc` `legacy-peer-deps=true` only because of launchdarkly-react-native-client-sdk (not needed by us yet).

**RN library best practice (callstack react-native-builder-bob 0.43 / create-react-native-library 0.63, react-native-brownfield 5.x)**
- Libraries ship babel-compiled `lib/module` + `lib/commonjs` + `lib/typescript` via `bob build`, with `react-native`/`source` fields pointing at `src/` so Metro consumes TS directly in dev. A webpack UMD bundle is wrong for Metro (kills platform-extension resolution and RN babel transforms).
- Metro monorepo config: `watchFolders = [workspaceRoot]`, `resolver.nodeModulesPaths = [pkg/node_modules, root/node_modules]`.
- `react-native-brownfield` (XCFramework/AAR packaging for native host apps) applies to an RN **app** shell, needs RN >= 0.78, and is a later concern. Not part of this scaffold; the package is a JS/TS library consumed by RN apps.
- `create-react-native-library` was evaluated and rejected: it emits yarn/lefthook/its own eslint+prettier+turbo config that conflicts with the repo's template. We use the repo template and layer bob on top.

**Decisions confirmed with Andrew**
- Target RN 0.77.3 / React 18.3.1 (match mobile app; peer range `>=0.77.0`). No React 19.
- No example app in this chain (machine has no CocoaPods/Android SDK; cannot verify). Metro is exercised via a `react-native bundle` smoke test instead.
- End state: push branch and open a **draft PR** via `/create-pr`.

**My calls**
- Package: `packages/payment-sdk-react-native`, npm name `@cloudbeds/payment-sdk-react-native`, version `0.0.1`, acronym/commitlint scope `rn`.
- Branch: `feat/PAYM-17456-rn-package-scaffold` off `main`.
- Deviations from the repo template, all justified by RN: react-native-builder-bob instead of webpack; jest 29 with `preset: 'react-native'` instead of ts-jest 27; TypeScript ^5.8 extending `@react-native/typescript-config`; publish from package root with `files` instead of the `dist/` + `copy:pkg` pattern. Publish workflow (template step 10) is out of scope and noted in the plan doc.
- Chain file path is the one Andrew asked for (`rn-package-scaffold-prompt.md`). It lacks the `-YYYY-MM-DD-` date so the picker sorts it last; acceptable, flagged.

## What I will do after approval (and nothing else)

Write two files. I will **not** run the chain, touch `repos/payment-sdk-workspaces`, create branches, install anything, or open a PR. Running the chain is Andrew's call, via `./cb chain docs/prompts/rn-package-scaffold-prompt.md --stop-on-fail`.

1. `docs/prompts/rn-package-scaffold-prompt.md` - the chain (7 steps, `-----[NEXT_PROMPT]-----` delimited; every step body starts with the verbatim preamble from `docs/prompts/chain-step-preamble.md`).
2. `docs/tickets/paym/paym-17456-rn-package-scaffold.md` - companion plan/status doc every step reads first and appends `## Status - YYYY-MM-DD - step N` to (required by preamble items 1 and 4; steps share nothing but the filesystem). Contains the target package spec below verbatim so steps do not re-derive it.

## Chain design

Chain-level metadata:
```
cwd: repos/payment-sdk-workspaces
category: PAYM
permissions: auto
effort: medium
```
Run with `./cb chain docs/prompts/rn-package-scaffold-prompt.md --stop-on-fail` (steps depend on each other; default is continue-on-fail). Each step commits its own work so the chain is resumable with `--resume`.

### Step 1 - Branch and copy the template
- `git -C repos/payment-sdk-workspaces status --porcelain` must be clean apart from `.secrets.act`; abort if not (report, do not stash).
- `git fetch origin && git checkout main && git pull --ff-only`, then `git checkout -b feat/PAYM-17456-rn-package-scaffold`.
- `cp -R templates/new-child-package packages/payment-sdk-react-native`; replace every `PACKAGE-NAME` with `payment-sdk-react-native`; `INSERT_NEW_PACKAGE_NAME` occurrences will be deleted in step 2 with webpack.
- CODEOWNERS: `@andrew-s-faulkner`, `@rbilash`, plus Wylan's GitHub handle if resolvable via `gh api` (search commits by author name in cloudbeds/payment-sdk-workspaces or cloudbeds/mobile); otherwise leave a `# TODO: add Wylan` line.
- Replace `.eslintrc` with the `.eslintrc.js` shape used by `packages/frontend-logger` (`tsconfigRootDir: __dirname`, `project: './tsconfig.eslint.json'`, jest `consistent-test-it` rule). Fix the `__tests___` typo in `tsconfig.eslint.json` to `__tests__`.
- README.md: replace template checklist with a short package README (purpose, "not yet wired to payment-sdk", how to build/test, Confluence links).
- Commit: `feat: scaffold payment-sdk-react-native from package template` (scope-less on purpose; `rn` scope is registered in step 6).

### Step 2 - Convert to a React Native library package
Rewrite `packages/payment-sdk-react-native/package.json` to the spec below, delete `webpack.config.js` and `webpack.build.js`, add `babel.config.js`, `metro.config.js`, `tsconfig.json`, `tsconfig.build.json`, `jest.config.js`, update `.gitignore` (`lib/`, `coverage/`), replace `src/index.ts` with a placeholder that actually imports `react-native`.

package.json essentials:
```json
{
  "name": "@cloudbeds/payment-sdk-react-native",
  "version": "0.0.1",
  "description": "React Native implementation of the Cloudbeds Payment SDK (scaffold)",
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
  "scripts": {
    "build": "npm run clean && bob build",
    "clean": "rimraf lib",
    "lint": "eslint --fix --ext js,ts,tsx src/",
    "lint:check": "eslint --max-warnings 5 --ext js,ts,tsx src/",
    "lint:fix": "eslint --fix --ext js,ts,tsx src/",
    "lint:ts": "tsc --noEmit -p tsconfig.json",
    "lint:staged": "lint-staged --allow-empty",
    "prettier": "<same as template>",
    "prettier:check": "<same as template>",
    "test": "jest",
    "test:ci": "jest --coverage --verbose",
    "bundle:smoke": "<added in step 5>"
  },
  "peerDependencies": { "react": ">=18.3.1", "react-native": ">=0.77.0" },
  "devDependencies": {
    "@babel/core": "^7.25.2", "@babel/preset-env": "^7.25.3", "@babel/runtime": "^7.25.0",
    "@react-native-community/cli": "15.1.3",
    "@react-native/babel-preset": "0.77.3",
    "@react-native/metro-config": "0.77.3",
    "@react-native/typescript-config": "0.77.3",
    "@testing-library/react-native": "^13.2.0",
    "@types/jest": "^29.5.14", "@types/react": "^18.3.12", "@types/react-test-renderer": "^18.3.0",
    "jest": "^29.7.0",
    "react": "18.3.1", "react-native": "0.77.3", "react-test-renderer": "18.3.1",
    "react-native-builder-bob": "^0.43.0",
    "typescript": "^5.8.3",
    "@cloudbeds/eslint-config": "^2.5.0", "@typescript-eslint/eslint-plugin": "^5.56.0",
    "eslint": "^8.36.0", "eslint-plugin-no-comments": "^1.1.10",
    "lint-staged": "^15.2.10", "prettier": "^3.3.3", "rimraf": "^6.0.1"
  },
  "react-native-builder-bob": {
    "source": "src", "output": "lib",
    "targets": ["commonjs", "module", ["typescript", { "project": "tsconfig.build.json" }]]
  },
  "lint-staged": { "*.{js,jsx,ts,tsx}": ["prettier --write", "npm run lint:fix"] },
  "publishConfig": { "registry": "https://npm.pkg.github.com" }
}
```
Other files:
- `babel.config.js`: `module.exports = { presets: ['module:@react-native/babel-preset'] };`
- `metro.config.js`: `getDefaultConfig(__dirname)` from `@react-native/metro-config`, `watchFolders: [workspaceRoot]` (`path.resolve(__dirname, '../..')`), `resolver.nodeModulesPaths: [pkg/node_modules, root/node_modules]`, `mergeConfig`.
- `tsconfig.json`: `extends: "@react-native/typescript-config/tsconfig.json"`, `compilerOptions: { rootDir: ".", outDir: "lib/typescript", declaration: true, jsx: "react-jsx", strict: true, skipLibCheck: true, types: ["jest"] }`, `include: ["src"]`, `exclude: ["lib","node_modules"]`. Do **not** extend the repo root tsconfig (its `include: packages/**/*` and web paths do not apply).
- `tsconfig.build.json`: extends `./tsconfig.json`, `exclude` adds `src/**/__tests__/**`, `src/**/__mocks__/**`.
- `tsconfig.eslint.json`: extends `./tsconfig.json`, include `src/**/*`.
- `jest.config.js`: `{ preset: 'react-native', testPathIgnorePatterns: ['<rootDir>/lib/', '<rootDir>/node_modules/'], testMatch: ['<rootDir>/src/**/__tests__/**/*.spec.{ts,tsx}'] }`.
- `src/index.ts`: `export { PaymentSdkPlaceholder } from './PaymentSdkPlaceholder'; export const PAYMENT_SDK_RN_VERSION = '0.0.1';`
- `src/PaymentSdkPlaceholder.tsx`: minimal `View`/`Text` component from `react-native` ("Payment SDK React Native - not yet wired to @cloudbeds/payment-sdk").
- Then `npm install` at repo root (npm workspaces picks the folder up via the `packages/*` glob; **no root `workspaces` edit is needed** - step 6 verifies this rather than editing). Do not add `legacy-peer-deps`; if a peer conflict appears, report the exact conflict and pin instead.
- Verify `node -e "require.resolve('react-native/package.json', {paths:['packages/payment-sdk-react-native']})"` resolves to 0.77.3 and that only one `react` is installed (`npm ls react --all 2>/dev/null | grep -c 'react@'` style check or `npm explain react`).
- Commit (includes `package-lock.json`): `feat: convert payment-sdk-react-native to a React Native library package`.

### Step 3 - Build and typecheck
- `npm run build -w @cloudbeds/payment-sdk-react-native`; assert `lib/commonjs/index.js`, `lib/module/index.js`, and a `.d.ts` for `index` exist. If bob emits the typescript output at a different path than `lib/typescript/src/index.d.ts`, fix `types`/`exports` to the real path (do not move the output).
- `npm run lint:ts -w @cloudbeds/payment-sdk-react-native` and `npm run lint:check -w @cloudbeds/payment-sdk-react-native` pass; `./psw paf` for formatting.
- `npm pack --dry-run -w @cloudbeds/payment-sdk-react-native` lists `lib/` and `src/` and no tests.
- Commit: `feat: build payment-sdk-react-native with react-native-builder-bob`.

### Step 4 - Tests through the monorepo pipeline
- Add `src/__tests__/index.spec.tsx`: renders `PaymentSdkPlaceholder` with `@testing-library/react-native`, asserts the text, and asserts `PAYMENT_SDK_RN_VERSION` equals package.json version. Follow CLAUDE.md conventions (`__tests__/`, `*.spec.ts(x)`, `import type`).
- `npm run test -w @cloudbeds/payment-sdk-react-native` passes.
- Root pipeline pickup: `npx turbo run test --filter=@cloudbeds/payment-sdk-react-native` and `npm run test` at root show the package in turbo's task list and green.
- Commit: `test: add smoke test for payment-sdk-react-native placeholder`.

### Step 5 - Metro bundle smoke test
- Add script `"bundle:smoke": "react-native bundle --platform ios --dev false --entry-file src/index.ts --bundle-output ./.smoke/index.ios.bundle --assets-dest ./.smoke --reset-cache"` and `.smoke/` to `.gitignore`. Run it from the package dir (uses `metro.config.js`).
- Assert the bundle exists, is non-empty, and `grep -q 'not yet wired' .smoke/index.ios.bundle`. Run once more for `--platform android`.
- Document the command in the package README. Commit: `chore: add Metro bundle smoke test for payment-sdk-react-native`.

### Step 6 - Wire into the monorepo root
- Verify workspace membership: `npm query .workspace --json | jq -r '.[].name'` includes the package (no edit expected; if the glob somehow does not match, add the explicit path).
- Root `package.json` scripts (alphabetically near siblings): `build:payment-sdk-react-native`, `lint:payment-sdk-react-native`, `lint:fix:payment-sdk-react-native`, `lint:ts:payment-sdk-react-native`, `test:payment-sdk-react-native`, `test:ci:payment-sdk-react-native`, `bundle:smoke:payment-sdk-react-native`, each `turbo run @cloudbeds/payment-sdk-react-native#<task>`.
- `turbo.json`: add a block after `@cloudbeds/card-reader#*` with `#build` (`outputs: ["lib/**"]`), `#lint`, `#lint:fix`, `#lint:ts`, `#lint:staged`, `#test`, `#test:ci`, `#bundle:smoke` (`outputs: [".smoke/**"]`, `cache: false`).
- `psw`: new `elif` branches `rnbld` (`build-rn`, `rn-build`, `bldrn`), `rntest` (`test-rn`, `rn-test`), `rnsmoke` (`smoke-rn`); add rows to the help table in the build section; keep ASCII table widths aligned.
- `commitlint.config.js`: add `'rn'` to `scope-enum`.
- Root `README.md` "Included packages": `**@cloudbeds/payment-sdk-react-native** [rn]` with a one-line note. `CLAUDE.md`: add to Packages list and the abbreviation table.
- Verify: `npm run build:payment-sdk-react-native`, `./psw rnbld`, `./psw rntest`, `./psw rnsmoke` all succeed; `./psw paf`.
- Commit (first scoped commit, proves the commitlint change): `feat(rn): register payment-sdk-react-native in turbo, root scripts, psw, and docs`.

### Step 7 - Full CI-parity verification, push, draft PR
- `preflight: gh`.
- From repo root run exactly what CI runs: `npm run lint:check`, `npm run test`, `npm run build`. All must pass; fix and commit if not (no `--no-verify`).
- `git push -u origin feat/PAYM-17456-rn-package-scaffold`.
- Open a **draft** PR against `main` with `/create-pr`, body summarising the package, the deviations from the template (bob, jest 29, TS 5), the smoke tests, and out-of-scope items (payment-sdk integration, example app, publish workflow, brownfield packaging). Link PAYM-17456 and the Confluence pages.
- Append final status with the PR URL to the plan doc.

## Verification (of the deliverable itself, no agents launched)
- `./cb chain docs/prompts/rn-package-scaffold-prompt.md --dry-run` reports 7 steps with the expected names and `cwd` (dry-run only parses and prints; it launches nothing).
- Every step body begins with the preamble block byte-identical to `docs/prompts/chain-step-preamble.md` (diff the extracted block).
- Companion doc exists at `docs/tickets/paym/paym-17456-rn-package-scaffold.md` and is referenced by name in every step.
- Later, when Andrew chooses to run it: `./cb chain docs/prompts/rn-package-scaffold-prompt.md --stop-on-fail`; success = draft PR open, CI green on it, `./psw rnbld && ./psw rntest && ./psw rnsmoke` green locally.
