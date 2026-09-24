# PAYM-17456 Scaffold payment-sdk-react-native package

cwd: repos/payment-sdk-workspaces
category: PAYM
permissions: auto
effort: medium

Plan doc for every step: `docs/tickets/paym/paym-17456-rn-package-scaffold.md`. Run with `./cb chain docs/prompts/rn-package-scaffold-prompt.md --stop-on-fail`.

## 1 - Branch and copy the package template

<!-- BEGIN CHAIN-STEP-PREAMBLE -->
**Standard chain-step constraints — follow these before and during the task below:**

1. **Read the plan doc first.** If this step (or the chain) references a plan or
   ticket doc (usually under `docs/tickets/`), read it in full before doing
   anything else. Follow what it establishes; do not rediscover or contradict it.
2. **All browser work goes through /pinchtab.** Use the `/pinchtab` skill for any
   browser automation. Never use Claude-in-Chrome (`mcp__claude-in-chrome__*`
   tools) — this step runs as an unattended background agent with no attended
   Chrome session, so those tools will hang or fail.
3. **Re-verify PR and Jira state at run time.** Reports from earlier chain steps
   about PR or Jira state may be stale or wrong. Before acting on such state,
   check it yourself: the `gh` CLI for PR/check/review state, the Jira REST API
   for ticket state. Trust what you verify, not what a previous step said.
4. **Append a dated status section on completion.** When this step's work is
   done, append a status section to the referenced plan doc (e.g.
   `## Status — YYYY-MM-DD — step N: <name>`) recording what was done, what was
   verified, and anything the next step needs. Use today's real date. If the
   step has no plan doc, put the same summary in your final message instead.
5. **End your final message with a `result:` line.** The very last line must be
   `result: <one-line summary of what this step did>` — nothing after it, not a
   sign-off, not a question, not a tool tally. The chain reads that line to know
   the step finished. Without it the runner has to infer completion from how
   your closing sentence is phrased, which is what makes chains stall.
<!-- END CHAIN-STEP-PREAMBLE -->

**Plan doc:** `docs/tickets/paym/paym-17456-rn-package-scaffold.md`. Read it in full first. All shell commands below run inside `repos/payment-sdk-workspaces` unless stated otherwise.

**Task:** create the feature branch and copy the repo's package template into place.

1. Preconditions. `git status --porcelain` must be empty apart from the untracked `.secrets.act`. If anything else is dirty, stop and report; do not stash or discard. Run `./cb branches` from the workspace root and note the current payment-sdk-workspaces branch in your status section.
2. Branch: `git fetch origin`, `git checkout main`, `git pull --ff-only`, `git checkout -b feat/PAYM-17456-rn-package-scaffold`. If the branch already exists locally or on origin, stop and report instead of reusing it.
3. Copy the template: `cp -R templates/new-child-package packages/payment-sdk-react-native`. Replace every occurrence of `PACKAGE-NAME` under `packages/payment-sdk-react-native/` with `payment-sdk-react-native` (`grep -rl PACKAGE-NAME packages/payment-sdk-react-native` must return nothing afterwards). Leave `INSERT_NEW_PACKAGE_NAME` in `webpack.config.js` alone; step 2 deletes that file.
4. `CODEOWNERS`: keep `* @andrew-s-faulkner` and `* @rbilash`, and add Wylan Swets if you can resolve his GitHub handle with `gh api` (for example `gh api 'search/commits?q=author-name:"Wylan Swets"+repo:cloudbeds/mobile' --jq '.items[0].author.login'`, or the author of commits touching `src/Components/Stripe/StripeReaderProvider.tsx` in `cloudbeds/mobile`). If you cannot resolve it with confidence, add the line `# TODO: add Wylan Swets once his GitHub handle is confirmed` instead of guessing.
5. Replace the template's `.eslintrc` with `.eslintrc.js` exactly as specified in the plan doc, and fix the `__tests___` typo in `tsconfig.eslint.json` by replacing the file with the plan doc's `tsconfig.eslint.json`.
6. Rewrite `packages/payment-sdk-react-native/README.md` as a real package README: what the package is (React Native implementation of the Payment SDK, scaffold only, not yet wired to `@cloudbeds/payment-sdk`), links to the epic PAYM-17456 and the four Confluence pages listed in the plan doc, and a "Development" section with `npm run build`, `npm run test`, `npm run lint:check` for the workspace (`npm run <script> -w @cloudbeds/payment-sdk-react-native` from the repo root). Steps 5 and 6 will add the smoke test and `./psw` aliases to this README.
7. Run `./psw paf` so prettier is clean, then `git add packages/payment-sdk-react-native` and commit with the message `feat: scaffold payment-sdk-react-native from package template` (no scope on purpose; the `rn` scope is registered in step 6). The husky hooks must pass; do not use `--no-verify`.
8. Append your status section to the plan doc (branch name, files created, Wylan handle resolved or not, commit SHA).

-----[NEXT_PROMPT]-----

## 2 - Convert the package to a React Native library

effort: high

<!-- BEGIN CHAIN-STEP-PREAMBLE -->
**Standard chain-step constraints — follow these before and during the task below:**

1. **Read the plan doc first.** If this step (or the chain) references a plan or
   ticket doc (usually under `docs/tickets/`), read it in full before doing
   anything else. Follow what it establishes; do not rediscover or contradict it.
2. **All browser work goes through /pinchtab.** Use the `/pinchtab` skill for any
   browser automation. Never use Claude-in-Chrome (`mcp__claude-in-chrome__*`
   tools) — this step runs as an unattended background agent with no attended
   Chrome session, so those tools will hang or fail.
3. **Re-verify PR and Jira state at run time.** Reports from earlier chain steps
   about PR or Jira state may be stale or wrong. Before acting on such state,
   check it yourself: the `gh` CLI for PR/check/review state, the Jira REST API
   for ticket state. Trust what you verify, not what a previous step said.
4. **Append a dated status section on completion.** When this step's work is
   done, append a status section to the referenced plan doc (e.g.
   `## Status — YYYY-MM-DD — step N: <name>`) recording what was done, what was
   verified, and anything the next step needs. Use today's real date. If the
   step has no plan doc, put the same summary in your final message instead.
5. **End your final message with a `result:` line.** The very last line must be
   `result: <one-line summary of what this step did>` — nothing after it, not a
   sign-off, not a question, not a tool tally. The chain reads that line to know
   the step finished. Without it the runner has to infer completion from how
   your closing sentence is phrased, which is what makes chains stall.
<!-- END CHAIN-STEP-PREAMBLE -->

**Plan doc:** `docs/tickets/paym/paym-17456-rn-package-scaffold.md`. Read it in full first. All shell commands run inside `repos/payment-sdk-workspaces`; confirm `git branch --show-current` prints `feat/PAYM-17456-rn-package-scaffold` before touching anything.

**Task:** replace the template's webpack/ts-jest setup with the React Native library setup from the plan doc's "Target package spec" section, then install dependencies.

1. In `packages/payment-sdk-react-native/`: delete `webpack.config.js` and `webpack.build.js`. Write `package.json`, `babel.config.js`, `metro.config.js`, `tsconfig.json`, `tsconfig.build.json`, `jest.config.js`, `src/index.ts`, and `src/PaymentSdkPlaceholder.tsx` exactly as given in the plan doc (omit the `bundle:smoke` script for now; step 5 adds it). Delete the template's `src/__tests__/index.spec.ts`; step 4 writes the real test. Add `lib/`, `.smoke/`, and `coverage/` to the package `.gitignore`.
2. From the repo root run `npm install`. npm workspaces picks the new directory up through the `packages/*` glob, so do not edit the root `workspaces` field. Do not add `legacy-peer-deps` or `--force`. If npm reports a peer conflict, record the exact conflict in your status section and resolve it by pinning the offending version in the package's devDependencies, then re-run `npm install`.
3. Verify the install:
   - `node -p "require(require.resolve('react-native/package.json', {paths:['packages/payment-sdk-react-native']})).version"` prints `0.77.3`.
   - `npm explain react` shows a single `react@18.3.1` (hoisted). If a second React copy appears, stop and report; do not proceed with duplicate React.
   - `npm query .workspace --json | jq -r '.[].name'` lists `@cloudbeds/payment-sdk-react-native`.
4. Run `./psw paf`. Then `git add -A packages/payment-sdk-react-native package-lock.json` and commit with `feat: convert payment-sdk-react-native to a React Native library package`. Hooks must pass without `--no-verify`. If `lint:staged` fails on the new files, fix the lint issues (do not weaken rules) and retry.
5. Append your status section to the plan doc, including the resolved versions of `react-native`, `react`, `jest`, `typescript`, and `react-native-builder-bob` inside the package, and any peer-conflict pins you had to make.

-----[NEXT_PROMPT]-----

## 3 - Build and typecheck the package

<!-- BEGIN CHAIN-STEP-PREAMBLE -->
**Standard chain-step constraints — follow these before and during the task below:**

1. **Read the plan doc first.** If this step (or the chain) references a plan or
   ticket doc (usually under `docs/tickets/`), read it in full before doing
   anything else. Follow what it establishes; do not rediscover or contradict it.
2. **All browser work goes through /pinchtab.** Use the `/pinchtab` skill for any
   browser automation. Never use Claude-in-Chrome (`mcp__claude-in-chrome__*`
   tools) — this step runs as an unattended background agent with no attended
   Chrome session, so those tools will hang or fail.
3. **Re-verify PR and Jira state at run time.** Reports from earlier chain steps
   about PR or Jira state may be stale or wrong. Before acting on such state,
   check it yourself: the `gh` CLI for PR/check/review state, the Jira REST API
   for ticket state. Trust what you verify, not what a previous step said.
4. **Append a dated status section on completion.** When this step's work is
   done, append a status section to the referenced plan doc (e.g.
   `## Status — YYYY-MM-DD — step N: <name>`) recording what was done, what was
   verified, and anything the next step needs. Use today's real date. If the
   step has no plan doc, put the same summary in your final message instead.
5. **End your final message with a `result:` line.** The very last line must be
   `result: <one-line summary of what this step did>` — nothing after it, not a
   sign-off, not a question, not a tool tally. The chain reads that line to know
   the step finished. Without it the runner has to infer completion from how
   your closing sentence is phrased, which is what makes chains stall.
<!-- END CHAIN-STEP-PREAMBLE -->

**Plan doc:** `docs/tickets/paym/paym-17456-rn-package-scaffold.md`. Read it in full first. All shell commands run inside `repos/payment-sdk-workspaces` on branch `feat/PAYM-17456-rn-package-scaffold`.

**Task:** get the package compiling with react-native-builder-bob and passing typecheck and lint.

1. `npm run build -w @cloudbeds/payment-sdk-react-native`. It must exit 0 and produce `packages/payment-sdk-react-native/lib/commonjs/index.js`, `lib/module/index.js`, and an `index.d.ts` under `lib/typescript/`. Run `find packages/payment-sdk-react-native/lib -name 'index.d.ts'` and compare the real path with the `types` and `exports["."].types` fields in `package.json`. If they differ, update the two fields to the real path (do not move bob's output or add a copy step).
2. `npm run lint:ts -w @cloudbeds/payment-sdk-react-native` (tsc, no emit) must pass. If `@react-native/typescript-config` settings conflict with the `types: ["jest"]` line or `jsx`, fix `tsconfig.json` minimally and record the change in your status section.
3. `npm run lint:check -w @cloudbeds/payment-sdk-react-native` must pass with the repo's shared `@cloudbeds/eslint-config`. Fix code, not rules. If a rule is genuinely wrong for React Native (for example something that assumes `react-dom`), disable it per-file with a comment explaining why, and note it in the status section.
4. `npm pack --dry-run -w @cloudbeds/payment-sdk-react-native` must list `lib/` and `src/` files and must not list anything under `__tests__` or `__mocks__`.
5. Confirm `lib/` is ignored: `git status --porcelain packages/payment-sdk-react-native` must show no `lib/` entries.
6. `./psw paf`, then commit any changes with `feat: build payment-sdk-react-native with react-native-builder-bob`. If nothing changed after step 2 verification, say so in the status section instead of making an empty commit.
7. Append your status section to the plan doc with the exact `lib/` tree (`find packages/payment-sdk-react-native/lib -type f`) and the final `types` path.

-----[NEXT_PROMPT]-----

## 4 - Run RN tests through the monorepo test pipeline

<!-- BEGIN CHAIN-STEP-PREAMBLE -->
**Standard chain-step constraints — follow these before and during the task below:**

1. **Read the plan doc first.** If this step (or the chain) references a plan or
   ticket doc (usually under `docs/tickets/`), read it in full before doing
   anything else. Follow what it establishes; do not rediscover or contradict it.
2. **All browser work goes through /pinchtab.** Use the `/pinchtab` skill for any
   browser automation. Never use Claude-in-Chrome (`mcp__claude-in-chrome__*`
   tools) — this step runs as an unattended background agent with no attended
   Chrome session, so those tools will hang or fail.
3. **Re-verify PR and Jira state at run time.** Reports from earlier chain steps
   about PR or Jira state may be stale or wrong. Before acting on such state,
   check it yourself: the `gh` CLI for PR/check/review state, the Jira REST API
   for ticket state. Trust what you verify, not what a previous step said.
4. **Append a dated status section on completion.** When this step's work is
   done, append a status section to the referenced plan doc (e.g.
   `## Status — YYYY-MM-DD — step N: <name>`) recording what was done, what was
   verified, and anything the next step needs. Use today's real date. If the
   step has no plan doc, put the same summary in your final message instead.
5. **End your final message with a `result:` line.** The very last line must be
   `result: <one-line summary of what this step did>` — nothing after it, not a
   sign-off, not a question, not a tool tally. The chain reads that line to know
   the step finished. Without it the runner has to infer completion from how
   your closing sentence is phrased, which is what makes chains stall.
<!-- END CHAIN-STEP-PREAMBLE -->

**Plan doc:** `docs/tickets/paym/paym-17456-rn-package-scaffold.md`. Read it in full first. All shell commands run inside `repos/payment-sdk-workspaces` on branch `feat/PAYM-17456-rn-package-scaffold`.

**Task:** add the first React Native test and prove it runs both directly and through turbo.

1. Create `packages/payment-sdk-react-native/src/__tests__/index.spec.tsx` as specified in the plan doc (renders `PaymentSdkPlaceholder` with `@testing-library/react-native`, asserts the placeholder text, asserts `PAYMENT_SDK_RN_VERSION` equals the `package.json` version). Follow the repo CLAUDE.md test conventions: `__tests__/` beside the code under test, `*.spec.tsx`, `import type` for type-only imports, `it` not `test`.
2. `npm run test -w @cloudbeds/payment-sdk-react-native` must pass using the `react-native` jest preset. If the preset fails to transform something in `node_modules` (a `SyntaxError: Cannot use import statement` style failure), add a `transformIgnorePatterns` entry to `jest.config.js` that whitelists only the failing package, following the pattern `node_modules/(?!(react-native|@react-native|@testing-library)/)`. Do not switch the preset to ts-jest.
3. Pipeline pickup, both from the repo root:
   - `npx turbo run test --filter=@cloudbeds/payment-sdk-react-native` runs the package's test task and passes.
   - `npm run test` (the root script, same as CI) lists `@cloudbeds/payment-sdk-react-native:test` among the executed tasks and finishes green. Capture the turbo summary line showing the task count.
4. `npm run lint:check -w @cloudbeds/payment-sdk-react-native` still passes with the test file present (the `tsconfig.eslint.json` includes `src/**/*`, so the test is linted).
5. `./psw paf`, then `git add packages/payment-sdk-react-native` and commit with `test: add smoke test for payment-sdk-react-native placeholder`.
6. Append your status section to the plan doc with the jest output summary and the turbo task list from the root run.

-----[NEXT_PROMPT]-----

## 5 - Metro bundle smoke test

<!-- BEGIN CHAIN-STEP-PREAMBLE -->
**Standard chain-step constraints — follow these before and during the task below:**

1. **Read the plan doc first.** If this step (or the chain) references a plan or
   ticket doc (usually under `docs/tickets/`), read it in full before doing
   anything else. Follow what it establishes; do not rediscover or contradict it.
2. **All browser work goes through /pinchtab.** Use the `/pinchtab` skill for any
   browser automation. Never use Claude-in-Chrome (`mcp__claude-in-chrome__*`
   tools) — this step runs as an unattended background agent with no attended
   Chrome session, so those tools will hang or fail.
3. **Re-verify PR and Jira state at run time.** Reports from earlier chain steps
   about PR or Jira state may be stale or wrong. Before acting on such state,
   check it yourself: the `gh` CLI for PR/check/review state, the Jira REST API
   for ticket state. Trust what you verify, not what a previous step said.
4. **Append a dated status section on completion.** When this step's work is
   done, append a status section to the referenced plan doc (e.g.
   `## Status — YYYY-MM-DD — step N: <name>`) recording what was done, what was
   verified, and anything the next step needs. Use today's real date. If the
   step has no plan doc, put the same summary in your final message instead.
5. **End your final message with a `result:` line.** The very last line must be
   `result: <one-line summary of what this step did>` — nothing after it, not a
   sign-off, not a question, not a tool tally. The chain reads that line to know
   the step finished. Without it the runner has to infer completion from how
   your closing sentence is phrased, which is what makes chains stall.
<!-- END CHAIN-STEP-PREAMBLE -->

**Plan doc:** `docs/tickets/paym/paym-17456-rn-package-scaffold.md`. Read it in full first. All shell commands run inside `repos/payment-sdk-workspaces` on branch `feat/PAYM-17456-rn-package-scaffold`.

**Task:** prove Metro can bundle the package for both platforms using the monorepo-aware `metro.config.js`. There is no native toolchain on this machine, so this is the build verification for the RN side.

1. Add the `bundle:smoke` script to `packages/payment-sdk-react-native/package.json` exactly as written in the plan doc (iOS bundle, then Android bundle, both into `./.smoke/`). Confirm `.smoke/` is in the package `.gitignore`.
2. From `packages/payment-sdk-react-native/` run `npm run bundle:smoke`. It must exit 0. Then assert:
   - `.smoke/index.ios.bundle` and `.smoke/index.android.bundle` both exist and are larger than 10 KB (`wc -c`).
   - `grep -c 'not yet wired to @cloudbeds/payment-sdk' .smoke/index.ios.bundle` is at least 1 (the placeholder string survived the bundle).
   If Metro cannot resolve `react-native` or `@babel/runtime` from the hoisted root `node_modules`, the fix belongs in `metro.config.js` (`resolver.nodeModulesPaths`, `watchFolders`), not in copying modules around. Record any config change in the status section.
3. Add a "Metro smoke test" section to the package README describing `npm run bundle:smoke` and what it proves. Also add `.smoke/` handling to the package `clean` script if it is not already there (the plan doc's `clean` already includes it).
4. `./psw paf`, `git status --porcelain` must show no `.smoke/` files, then `git add packages/payment-sdk-react-native` and commit with `chore: add Metro bundle smoke test for payment-sdk-react-native`.
5. Append your status section to the plan doc with both bundle sizes and the grep count.

-----[NEXT_PROMPT]-----

## 6 - Wire the package into the monorepo root

<!-- BEGIN CHAIN-STEP-PREAMBLE -->
**Standard chain-step constraints — follow these before and during the task below:**

1. **Read the plan doc first.** If this step (or the chain) references a plan or
   ticket doc (usually under `docs/tickets/`), read it in full before doing
   anything else. Follow what it establishes; do not rediscover or contradict it.
2. **All browser work goes through /pinchtab.** Use the `/pinchtab` skill for any
   browser automation. Never use Claude-in-Chrome (`mcp__claude-in-chrome__*`
   tools) — this step runs as an unattended background agent with no attended
   Chrome session, so those tools will hang or fail.
3. **Re-verify PR and Jira state at run time.** Reports from earlier chain steps
   about PR or Jira state may be stale or wrong. Before acting on such state,
   check it yourself: the `gh` CLI for PR/check/review state, the Jira REST API
   for ticket state. Trust what you verify, not what a previous step said.
4. **Append a dated status section on completion.** When this step's work is
   done, append a status section to the referenced plan doc (e.g.
   `## Status — YYYY-MM-DD — step N: <name>`) recording what was done, what was
   verified, and anything the next step needs. Use today's real date. If the
   step has no plan doc, put the same summary in your final message instead.
5. **End your final message with a `result:` line.** The very last line must be
   `result: <one-line summary of what this step did>` — nothing after it, not a
   sign-off, not a question, not a tool tally. The chain reads that line to know
   the step finished. Without it the runner has to infer completion from how
   your closing sentence is phrased, which is what makes chains stall.
<!-- END CHAIN-STEP-PREAMBLE -->

**Plan doc:** `docs/tickets/paym/paym-17456-rn-package-scaffold.md`. Read it in full first, especially the "Root registration spec" section. All shell commands run inside `repos/payment-sdk-workspaces` on branch `feat/PAYM-17456-rn-package-scaffold`.

**Task:** register the package everywhere the repo tracks packages by hand: root `package.json` scripts, `turbo.json`, `psw`, `commitlint.config.js`, root `README.md`, and `CLAUDE.md`.

1. Workspaces: `npm query .workspace --json | jq -r '.[].name'` must already include `@cloudbeds/payment-sdk-react-native` (the root `workspaces` field is the glob `packages/*`). Only if it is missing, add `"packages/payment-sdk-react-native"` to the root `workspaces` array and re-run `npm install`; otherwise leave `workspaces` untouched and say so in the status section.
2. Root `package.json`: add the seven scripts listed in the plan doc, each of the form `turbo run @cloudbeds/payment-sdk-react-native#<task>`, placed next to the matching `*:card-reader` / `*:payment-sdk` scripts so the file stays grouped the way it is today.
3. `turbo.json`: add the `@cloudbeds/payment-sdk-react-native#*` block from the plan doc immediately after the `@cloudbeds/card-reader#*` entries, before the generic `build` task. Keep the file's existing formatting (one task per line, blank line between package blocks). Validate with `npx turbo run build --dry-run=json --filter=@cloudbeds/payment-sdk-react-native | jq '.tasks[].taskId'`.
4. `psw`: add the `rnbld`, `rntest`, and `rnsmoke` branches with the aliases from the plan doc, placed after the `pblbld` branch and written in the same `elif [ "$1" = "..." ] || ...` style as the neighbours. Add three rows to the help table in the build section (after `pblbld`), matching the column widths of the existing rows exactly so the ASCII table stays aligned. Run `sh -n psw` to syntax-check and `./psw help | grep -E 'rnbld|rntest|rnsmoke'` to confirm the rows render.
5. `commitlint.config.js`: add `'rn'` to `scope-enum`. Verify with `echo 'feat(rn): test' | npx commitlint`.
6. Root `README.md`: add the package to "Included packages" as specified. `CLAUDE.md`: add it to the Packages list and add `rn` to the Package Abbreviation Reference table.
7. Verify every new entry point from the repo root: `npm run build:payment-sdk-react-native`, `npm run test:payment-sdk-react-native`, `npm run lint:payment-sdk-react-native`, `npm run lint:ts:payment-sdk-react-native`, `./psw rnbld`, `./psw rntest`, `./psw rnsmoke`. All must exit 0.
8. `./psw paf`, then `git add package.json turbo.json psw commitlint.config.js README.md CLAUDE.md` (plus `package-lock.json` only if step 1 changed it) and commit with the first scoped message: `feat(rn): register payment-sdk-react-native in turbo, root scripts, psw, and docs`. This commit passing the `commit-msg` hook is the proof the scope was registered.
9. Append your status section to the plan doc listing each file changed and the output of the `./psw help` grep.

-----[NEXT_PROMPT]-----

## 7 - CI-parity verification, push, draft PR

preflight: gh

<!-- BEGIN CHAIN-STEP-PREAMBLE -->
**Standard chain-step constraints — follow these before and during the task below:**

1. **Read the plan doc first.** If this step (or the chain) references a plan or
   ticket doc (usually under `docs/tickets/`), read it in full before doing
   anything else. Follow what it establishes; do not rediscover or contradict it.
2. **All browser work goes through /pinchtab.** Use the `/pinchtab` skill for any
   browser automation. Never use Claude-in-Chrome (`mcp__claude-in-chrome__*`
   tools) — this step runs as an unattended background agent with no attended
   Chrome session, so those tools will hang or fail.
3. **Re-verify PR and Jira state at run time.** Reports from earlier chain steps
   about PR or Jira state may be stale or wrong. Before acting on such state,
   check it yourself: the `gh` CLI for PR/check/review state, the Jira REST API
   for ticket state. Trust what you verify, not what a previous step said.
4. **Append a dated status section on completion.** When this step's work is
   done, append a status section to the referenced plan doc (e.g.
   `## Status — YYYY-MM-DD — step N: <name>`) recording what was done, what was
   verified, and anything the next step needs. Use today's real date. If the
   step has no plan doc, put the same summary in your final message instead.
5. **End your final message with a `result:` line.** The very last line must be
   `result: <one-line summary of what this step did>` — nothing after it, not a
   sign-off, not a question, not a tool tally. The chain reads that line to know
   the step finished. Without it the runner has to infer completion from how
   your closing sentence is phrased, which is what makes chains stall.
<!-- END CHAIN-STEP-PREAMBLE -->

**Plan doc:** `docs/tickets/paym/paym-17456-rn-package-scaffold.md`. Read it in full first, including every status section from steps 1-6. All shell commands run inside `repos/payment-sdk-workspaces` on branch `feat/PAYM-17456-rn-package-scaffold`.

**Task:** run exactly what CI runs, push the branch, and open a draft PR.

1. `git status --porcelain` must be clean (apart from `.secrets.act`) and `git log --oneline main..HEAD` must show the six commits from steps 1-6. If any are missing, stop and report which step's commit is absent.
2. CI parity, from the repo root, in one bash call so the results are read together: `npm run lint:check && npm run test && npm run build`. These are the three commands `.github/workflows/on-push-or-pull-request-to-main.yml` runs. All three must pass. If something fails, fix it in the package (not by loosening root config), commit with a conventional message using the `rn` scope, and re-run all three. Never use `--no-verify`.
3. Confirm `gh auth status` is good (the preflight already checked, re-check anyway), then `git push -u origin feat/PAYM-17456-rn-package-scaffold`.
4. Open a **draft** PR against `main` using the `/create-pr` skill. Title: `feat(rn): PAYM-17456 scaffold payment-sdk-react-native package`. The body must cover: what the package is and is not (scaffold, no payment-sdk integration yet); RN 0.77.3 / React 18.3.1 targeting and why (matches `cloudbeds/mobile`); the deviations from `templates/new-child-package` (react-native-builder-bob instead of webpack, jest 29 with the `react-native` preset, TypeScript 5 via `@react-native/typescript-config`) and why; how it was verified (jest through turbo, `bob build`, Metro `bundle:smoke` for iOS and Android, the CI-parity run); the new `./psw rnbld` / `rntest` / `rnsmoke` aliases; and the out-of-scope list from the plan doc. Link PAYM-17456 and the four Confluence pages. Make sure the PR is created as a draft; if `/create-pr` produced a ready PR, convert it with `gh pr ready --undo`.
5. Verify with `gh pr view --json url,isDraft,baseRefName` that the PR exists, is a draft, and targets `main`. Do not post to Slack and do not request reviewers; Andrew will do that.
6. Append the final status section to the plan doc with the PR URL, the commit list, and the CI-parity command output summary.
