# PAYM-17589 web component E2E coverage

category: C
permissions: auto
model: sonnet
effort: medium

Ticket: PAYM-17589. Plan doc (written by step 1, read by steps 2 and 3):
`docs/tickets/paym/paym-17589-webcomponent-e2e.md`.
Run with `./cb chain docs/prompts/paym-17589-2026-09-16-webcomponent-e2e-prompt.md --stop-on-fail`.

Goal: give `packages/payment-element-webcomponent` real E2E coverage inside the shared
`packages/e2e-tests` Playwright suite in `repos/payment-sdk-workspaces`, on top of the
`feat/PAYM-17589-e2e-tests` branch (PR 492). Today the shared suite has projects for
`tokenization`, `payment-sdk` and `pay-by-link` only. The web component has three shallow
Playwright smoke tests of its own (`tests/integration/`, port 3005) that stay as they are.

Before launching, check one thing: the ai-workspace bash guardrail
(`scripts/hooks/bash-guardrails.sh`) currently blocks any `git commit` without a
`Co-Authored-By` trailer, while `.claude/rules/no-co-authored-by.md` forbids that trailer. Step 2
commits inside the child repo and will hit this. Align the guardrail with the rule first, or the
step stops at the commit and reports the conflict (the work stays on disk in the worktree).

Rules that apply to every step:
- Never merge. Never transition Jira. Never write to LaunchDarkly. Never post to Slack or Jira.
- `gh`, `git fetch`, `git push`, `npm install`/`npm ci` and any `playwright test` run (it listens
  on local ports) run with the Bash sandbox disabled. `gh` calls are prefixed with
  `GH_TOKEN=$(gh auth token --user andrew-s-faulkner)`.
- Do not kill any process you did not start. Port 3000 is held by other dev servers on this
  machine; the shared suite does not use it.
- Never worktree the top-level ai-workspace. A worktree inside `repos/payment-sdk-workspaces` is
  the expected way to implement without disturbing the main checkout.
- Plain English, no em dashes, in everything you write.

## Step 1: audit the web component and design the shared-suite coverage

model: opus
effort: medium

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

Ticket PAYM-17589. This step investigates and designs only. Do not edit anything under
`repos/`. Your deliverable is a new plan doc at
`docs/tickets/paym/paym-17589-webcomponent-e2e.md` in ai-workspace (do not commit it; step 3
does).

Rules: never merge, never transition Jira, never write LaunchDarkly, never post to Slack or Jira.
`gh` and `git fetch` run with the sandbox disabled, prefixed with
`GH_TOKEN=$(gh auth token --user andrew-s-faulkner)`. Plain English, no em dashes.

Work in `repos/payment-sdk-workspaces`. Run `git fetch origin` first. Read from
`origin/feat/PAYM-17589-e2e-tests` (use `git show origin/feat/PAYM-17589-e2e-tests:<path>` or a
throwaway `git worktree add` under `.worktrees/` that you remove at the end); do not check out
branches in the main checkout.

### 1. Confirm the gap still exists

Grep `packages/e2e-tests/` on `origin/feat/PAYM-17589-e2e-tests` for `webcomponent`,
`web-component`, `payment-element-webcomponent` and `cloudbeds-payment-element`. Expected: no
Playwright project, harness, page object or spec for the web component (the only mention is a
`dist/` static route in `server/mock-api.js` and a README ports row). If a `webcomponent` project
already exists, stop and report it in the plan doc instead of designing a duplicate.

Also run `GH_TOKEN=... gh pr view 498 --repo cloudbeds/payment-sdk-workspaces --json state,mergedAt`
and record whether PR 498 (`fix/PAYM-17589-e2e-pbl-port-and-spe-flake`, the PBL port 3106 fix)
has merged into `feat/PAYM-17589-e2e-tests`. Step 2 branches differently depending on this.

### 2. Read these, in this order, and record exact line numbers in the plan doc

Existing PAYM-17589 context (ai-workspace):
- `docs/tickets/paym/paym-17589-psw-e2e-and-unit-test-plan.md` sections 2, 3, 5 and the status
  blocks. It already decided: the web component's `test-server.js` was the seed for the shared
  mock server; turbo `@cloudbeds/psw-e2e-tests#test:e2e` depends on
  `@cloudbeds/payment-element-webcomponent#build`; ports 3001/3003/3005 belong to the web
  component package; the web component's own Playwright config was fixed from 3001 to 3005.
- `docs/tickets/paym/paym-17589-pr492-test-doc.html`: the 17 `W-PEW-01` to `W-PEW-17` workflow
  rows and manual section G (G1 to G11). Extract the row titles, current status and the G
  reference for each. Summary today: 3 automated (01, 12, 14), 4 partial (02, 04, 07, 09), 8
  uncovered (03, 05, 06, 10, 11, 13, 15, 16), 2 not applicable (08, 17).
- `tmp/handoffs/paym-17589-workflow-coverage-summary-2026-09-15.md` (short, one screen).
- `docs/tickets/paym/paym-17589-e2e-review-and-improvements.md` section 3.5: notes that
  `harness/payment-sdk/index.html` is a dead web-component harness that is never served. Check
  whether it still exists on the branch and say whether to delete it or reuse its ideas.

Shared suite (all under `packages/e2e-tests/`):
- `playwright.config.ts`: projects, `MOCK_API_PORT = 3105`, `PBL_PORT`, `webServer`.
- `server/mock-api.js`: `resolveScenario` and the `x-e2e-scenario` header (lines 23-26), the
  endpoint table (lines 40-114), `HARNESS_DIST`/`PACKAGES_DIR` (116-117), `serveStatic`
  (133-160), `/__e2e/info` (198), harness page routes `/tokenization`, `/tokenization/legacy`,
  `/payment-sdk` (251-268), `/static/` (271), `/bundles/payment-tokenization/` and
  `/bundles/payment-sdk/` (277-291), and the `.woff`/`.woff2` route that already reads from
  `packages/payment-element-webcomponent/dist` (294-303).
- `src/fixtures.ts`: `mockApi.setScenario`, `consoleGuard`, `consoleErrorAllowlist`,
  `primeStorage`/`primeStorageEnabled` (which localStorage keys it sets and when),
  `routeThirdParties`, `thirdPartyHits`, and the cloudbeds-escape assertion helpers.
- `src/pages/PaymentSdkHarness.ts` (the page-object shape to mirror: `goto`, `configure`,
  `waitForRender`, `waitForLoadEnd`, `validate`, `submit`, `getEvents`, `getEventsByName`,
  `waitForEvent`, `fillCardNumber`/`fillCardExpiry`/`fillCardCvc`, `overrideFeatureFlag`).
- `harness/payment-sdk/beng-harness.tsx`: `E2EHarnessConfig`, `window.__E2E__`,
  `window.harness.events`, `remount`, the Stripe publishable test key constant.
- `harness/rsbuild.config.ts` and `harness/template.html`: how harness pages are built and
  aliased to package `src/`. Note the alias points `@cloudbeds/payment-sdk` at 5.x source.
- `tests/payment-sdk/smoke.spec.ts` and `tests/payment-sdk/boot-settings.spec.ts` as spec
  style references. `tests/tokenization/imperative-api.spec.ts` for the window-event pattern.
- `README.md`: "What is covered", "Architecture", "Ports", "Add a harness preset or knob".
- `.env.example`.

Web component (`packages/payment-element-webcomponent/`):
- `src/web-component/webComponentConfig.ts`: the full attribute contract
  (`allowedPaymentMethods`, `amount`, `apiKey`, `capture`, `currency`, `env`, `guest` json,
  `isCfar` boolean, `labels`, `lang`, `csp-nonce`, the camelCase and hyphenated callback pairs
  `onRender`/`on-render` etc., `paymentMethodFilters`, `propertyId`, `scopedCss` boolean,
  `theme` json; `redirectAction` is a commented-out TODO).
- `src/web-component/createWebComponent.ts`, `components/PaymentElementWrapper.tsx`,
  `standalone.ts` (auto-registers `cloudbeds-payment-element`), `index.ts` (module entry that
  must not auto-register), `src/utils/parseAttribute.ts`.
- `tests/integration/test-page.html`, `test-server.js`, `webcomponent-load.spec.ts`: what the
  package already proves (W-PEW-01, 12, 14) and the "CRITICAL TIMING" localStorage priming
  (`__api_domain`, `__paym_sdk_api_url`, `__paym_sdk_base_url` set before the bundle loads).
- `package.json`: `@cloudbeds/payment-sdk` is `^4.11.2` and resolves to 4.14.0 from the
  package's own `node_modules`, while `packages/payment-sdk/src` is 5.11.0. `build` runs
  `script/build-all/build-all.sh` and produces `dist/cloudbeds-payment-element.min.js`
  (standalone), `dist/index.js` (cjs) and `dist/index.esm.js` (module).
- `demo/src/demo-setup.js`, `demo/src/demo.html.hbs`: how the demo wires callbacks.

### 3. Decide and write the plan doc

Write `docs/tickets/paym/paym-17589-webcomponent-e2e.md` with these sections. Follow the plain
English rule. Every decision gets one sentence of evidence (a file:line or a measurement).

**A. What to test.** Default to testing the built standalone bundle
`packages/payment-element-webcomponent/dist/cloudbeds-payment-element.min.js` exactly as
consumers get it (it bundles published SDK 4.14.0, not the 5.x source the harness aliases), served
by `server/mock-api.js`. turbo already builds it before `test:e2e`, so no new build step is
needed. If you find a reason to test against 5.x source instead, say so with evidence, but do not
bump `@cloudbeds/payment-sdk` in the web component's `package.json` as part of this work.

**B. Harness.** Recommend the shape. The default recommendation: a static
`harness/webcomponent/index.html` (no rsbuild entry needed because the bundle is a plain
`<script src>`), served by `mock-api.js` at `/webcomponent`, plus a
`/bundles/payment-element-webcomponent/` static route mirroring the two existing `/bundles/`
routes. The page reads `window.__E2E__` (attributes, which callback naming form to use, whether to
register via the standalone bundle or via a module import of `dist/index.esm.js`), sets the same
three localStorage keys before the script tag runs (or relies on the `primeStorage` fixture; say
which and why), creates the `<cloudbeds-payment-element>` with the requested attributes, records
every callback into `window.harness.events` with the same `{ name, data, ts }` shape as
`beng-harness.tsx`, and exposes `window.harness.setAttribute(name, value)` and
`window.harness.remount(overrides)`. Say how the Stripe publishable test key and `api-key` are
supplied (reuse the constants the suite already commits; no secrets).

**C. Page object.** `src/pages/WebComponentHarness.ts` mirroring `PaymentSdkHarness.ts`. List its
methods.

**D. Playwright project.** A `webcomponent` project in `playwright.config.ts` with `testDir
'./tests/webcomponent'` and `baseURL http://localhost:3105`. No new port and no new `webServer`
entry. State whether `consoleErrorAllowlist` needs anything for SDK 4.14.0 (check what the
package's own spec filters out and why).

**E. Spec list mapped to W-PEW rows.** One table: spec file, test title, W-PEW row(s), G item,
what the assertion is, and any `mockApi.setScenario` or `page.route` it needs. Cover at least:
- W-PEW-12: standalone bundle registers `cloudbeds-payment-element` from a plain script tag.
- W-PEW-13: `dist/index.esm.js` imported as a module does not register anything until the host
  calls `customElements.define`.
- W-PEW-01 and W-PEW-02: render callback delivers `validate` and `submit` via `onRender`
  property, `on-render` property and both attribute spellings.
- W-PEW-04 and W-PEW-09: missing and malformed `guest`, `theme`, `labels` fall back cleanly
  (component still renders, no `pageerror`, `on-error` fires or does not fire, per the code).
- W-PEW-05: `is-cfar` reaches the SDK (assert on what the SDK does with it, found in the code).
- W-PEW-06: `csp-nonce` lands on the tags the SDK injects.
- W-PEW-07: `scoped-css="false"` changes where styles are injected.
- W-PEW-10: `allowed-payment-methods` / `payment-method-filters` narrow the rendered list
  (use a `settings` scenario with several methods).
- W-PEW-11: changing `amount` or `currency` after mount re-renders.
- W-PEW-03: what "the component always tells the SDK the payment is done" means in
  `PaymentElementWrapper.tsx`, and a test that proves it through `on-submit`.
- One happy-path Stripe card submit through the component (Stripe test mode, `4242 4242 4242
  4242`), reusing the suite's card-fill helpers, asserting the `on-submit` payload and that no
  request escaped to a real Cloudbeds host.
Mark W-PEW-08, 15, 16, 17 as out of scope with one line each (08 and 17 are not applicable; 15 and
16 are the demo build and a 404 metadata link, both product or docs work, not shared-suite E2E).
Leave `packages/payment-element-webcomponent/tests/integration/` untouched; say so.

**F. Wiring and docs.** `README.md` changes ("What is covered" gets a web component section, the
ports table drops or reworded the 3001 "(reserved) Web component test page" row, 3005 stays as
"not E2E"), `.env.example` (probably nothing), `harness/rsbuild.config.ts` (nothing if static
HTML), `mock-api.js` routes, `playwright.config.ts` project. Confirm `packages/e2e-tests`'s
`lint` script already covers `harness/`, `tests/` and `src/` so new files are linted.

**G. Gates for step 2.** From `packages/e2e-tests` unless noted, sandbox disabled: `npm run
build:harness` if anything under `harness/` is bundled; `npx playwright test --project=webcomponent
--reporter=list`; `npx playwright test --project=webcomponent --repeat-each=3 --reporter=list` as
the flake gate (must be 100%); `npm run lint` and `npm run lint:check`; then `npm run test:e2e`
from the repo root twice, both fully green. Record the expected new test count.

**H. Branching for step 2.** Base branch is `feat/PAYM-17589-e2e-tests`. New branch
`test/PAYM-17589-e2e-webcomponent`. If PR 498 has merged, branch from
`origin/feat/PAYM-17589-e2e-tests`. If it has not, branch from
`origin/fix/PAYM-17589-e2e-pbl-port-and-spe-flake` so local full-suite runs are green, and note
that the PR is stacked on 498 (GitHub drops 498's commits from the diff once it merges).

Finish with the preamble's status block. No files under `repos/` changed; nothing committed.

-----[NEXT_PROMPT]-----

## Step 2: implement the webcomponent project, harness, page object and specs

model: sonnet
effort: high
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

Ticket PAYM-17589. Plan doc: `docs/tickets/paym/paym-17589-webcomponent-e2e.md`. Read it in
full, including step 1's status block. Implement sections B to F exactly as it decides; where it
left a choice open, pick the smaller change and record why in your status block.

Rules: never merge, never transition Jira, never write LaunchDarkly, never post to Slack or Jira.
`gh`, `git fetch`, `git push`, `npm ci`/`npm install`, and every `playwright test` or `npm run
test:e2e` run (they listen on local ports) run with the Bash sandbox disabled. `gh` calls are
prefixed with `GH_TOKEN=$(gh auth token --user andrew-s-faulkner)`. Do not kill any process you
did not start; port 3000 is held by other dev servers and the shared suite does not use it. Plain
English, no em dashes, in code comments and docs too.

### Branch and worktree

In `repos/payment-sdk-workspaces`: `git fetch origin`, then re-check PR 498's state yourself with
`gh pr view 498 --repo cloudbeds/payment-sdk-workspaces --json state,mergedAt`. Create a worktree
at `repos/payment-sdk-workspaces/.worktrees/PAYM-17589-e2e-webcomponent` on a new branch
`test/PAYM-17589-e2e-webcomponent`, based on `origin/feat/PAYM-17589-e2e-tests` if 498 is merged,
otherwise on `origin/fix/PAYM-17589-e2e-pbl-port-and-spe-flake` (plan doc section H). Never
check out branches in the main checkout and never worktree the ai-workspace root. Run `npm ci`
in the worktree (sandbox disabled) and `npm run build` once so
`packages/payment-element-webcomponent/dist/` and the other bundles exist.

### Implement

Only touch `packages/e2e-tests/` (plus `turbo.json` or root `package.json` only if the plan doc
says a wiring change is needed; it expects none). Do not change anything under
`packages/payment-element-webcomponent/`, do not bump its `@cloudbeds/payment-sdk` version, and
leave its `tests/integration/` as is.

Expected files, per the plan doc:
- `packages/e2e-tests/harness/webcomponent/index.html` (or the shape the plan doc chose).
- `packages/e2e-tests/server/mock-api.js`: `/webcomponent` page route next to `/payment-sdk`
  (line 264 area) and a `/bundles/payment-element-webcomponent/` static route next to the two
  existing `/bundles/` routes, both using `serveStatic` so paths stay confined.
- `packages/e2e-tests/src/pages/WebComponentHarness.ts`.
- `packages/e2e-tests/playwright.config.ts`: the `webcomponent` project.
- `packages/e2e-tests/tests/webcomponent/*.spec.ts` covering every row in plan doc section E.
  Use the shared `test`/`expect` from `src/fixtures.ts` so `consoleGuard`, `routeThirdParties`
  and the cloudbeds-escape assertions apply. No raw selectors in specs; add helpers to the page
  object. No `console.log` noise. Every spec that submits asserts no request escaped to a real
  Cloudbeds host.
- `packages/e2e-tests/README.md` and, if needed, `.env.example`.

Follow the existing style: 2-space indent, single quotes, the import order eslint enforces, test
titles that say what is proved. Write no comments except where the reason is not obvious.

### Gates (sandbox disabled, from the worktree's `packages/e2e-tests` unless noted)

Run the gates from plan doc section G. At minimum, and in this order:
1. `npm run build:harness` if anything under `harness/` is bundled.
2. `npx playwright test --project=webcomponent --reporter=list` until green.
3. `npx playwright test --project=webcomponent --repeat-each=3 --reporter=list` must be 100%.
   If a test flakes, fix the cause (wait on a harness event, not a sleep); do not add retries or
   widen `consoleErrorAllowlist` to hide it.
4. `npm run lint` then `npm run lint:check` (zero warnings).
5. From the worktree root: `npm run test:e2e` twice, both fully green. Record totals as
   `N passed / M skipped / 0 failed` and the run time.
Save each run's output under ai-workspace `tmp/handoffs/` with the prefix
`paym-17589-webcomponent-e2e-step2-` and name the files in your status block.

### Commit and push

Commit in logical pieces on `test/PAYM-17589-e2e-webcomponent`, for example one commit for the
harness plus mock-api routes plus page object plus project, one for the specs, one for the README.
Message format `test(e2e): PAYM-17589 <what>`, every line under 100 characters, a short body
only when the why is not obvious. No `Co-Authored-By` or any other attribution trailer
(`.claude/rules/no-co-authored-by.md`). Never use `--no-verify`. If the ai-workspace bash
guardrail blocks the commit because the trailer is missing, do not add the trailer and do not
bypass the hook: leave the changes staged in the worktree, write the status block explaining the
block, and end the step. Otherwise push with `git push -u origin test/PAYM-17589-e2e-webcomponent`
(sandbox disabled) and confirm `git status` is clean and the local head equals the remote.

Finish with the preamble's status block: branch, base used and why, commit hashes, files changed,
every gate's numbers, log file names, and the exact test count step 3 should quote. Leave the
worktree in place for step 3.

-----[NEXT_PROMPT]-----

## Step 3: open the PR, watch checks, write the handoff

model: sonnet
effort: medium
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

Ticket PAYM-17589. Plan doc: `docs/tickets/paym/paym-17589-webcomponent-e2e.md`. Read it in
full, including step 2's status block.

Rules: never merge. Never transition Jira, never write LaunchDarkly, never post to Slack or Jira.
`gh`, `git fetch` and `git push` run with the sandbox disabled, prefixed with
`GH_TOKEN=$(gh auth token --user andrew-s-faulkner)`. Do not kill any process you did not start.
Plain English, no em dashes.

### Task

1. Verify the branch: `git -C repos/payment-sdk-workspaces fetch origin` and confirm
   `origin/test/PAYM-17589-e2e-webcomponent` exists and contains step 2's commits. If step 2
   ended without pushing (its status block will say why, for example the guardrail block), stop
   and report; do not try to commit for it.
2. Open the PR with the `/create-pr` skill from the worktree at
   `repos/payment-sdk-workspaces/.worktrees/PAYM-17589-e2e-webcomponent` (do not touch the main
   checkout). **Base branch: `feat/PAYM-17589-e2e-tests`**, not `main`, so this lands inside
   PR 492. Title `test(e2e): PAYM-17589 add web component coverage to the shared e2e suite`.
   Body under 2,000 characters: a two-sentence summary (the shared suite covered three of the
   four UI packages; this adds a `webcomponent` project that drives the built standalone bundle
   against the mock API), a short Changes list, a "Covers" line listing the W-PEW rows now
   automated (from the plan doc's section E table), how to test (the gates and numbers from
   step 2's status block), links to PAYM-17589 and PR 492, and, if step 2 based the branch on
   PR 498's branch, one line saying this PR is stacked on #498.
3. Watch checks with `gh pr checks <number> --repo cloudbeds/payment-sdk-workspaces --watch`
   (sandbox disabled). Note first, by reading
   `.github/workflows/on-push-or-pull-request-to-main.yml` lines 4-8, that the `E2E tests` job
   only runs for PRs into `main`, so it will not run here; the checks that do run are `AI PR
   Review` and `flag-existence`. If any check that does run fails, read the log, fix on the
   branch from the worktree, push, and watch again, up to three rounds. Do not merge.
4. Write `tmp/handoffs/paym-17589-webcomponent-e2e-summary-<today YYYY-MM-DD>.md` in
   ai-workspace. First line: "Not posted; Andrew posts." Then: PR URL, base branch, whether it is
   stacked on #498, commits, the W-PEW rows now automated and the ones left out with the one-line
   reason each, the new test count and the full-suite totals before and after (before is
   `182 passed / 2 skipped / 0 failed` on `feat/PAYM-17589-e2e-tests` with the PR 498 fix), the
   gate log file names from step 2, a note that the web component's own
   `tests/integration/` suite on port 3005 is unchanged, and one line saying PR 492's description
   could mention the new `webcomponent` project.
5. Append the preamble status block to the plan doc, then from the ai-workspace root stage with
   `git add -f` only `docs/tickets/paym/paym-17589-webcomponent-e2e.md` and
   `docs/prompts/paym-17589-2026-09-16-webcomponent-e2e-prompt.md` (both are gitignored paths,
   hence `-f`), and commit with `docs: PAYM-17589 web component e2e plan`. No attribution
   trailers; never `--no-verify`. If the ai-workspace guardrail blocks the commit over a missing
   trailer, leave the two files staged and say so in the final message instead of adding it. Do
   not push ai-workspace. Run `git show --stat HEAD` and paste the file list into the final
   message.

Final message: PR URL and check state, new test count and full-suite totals, commit hash and file
list (or the staged-but-blocked note), handoff path.
