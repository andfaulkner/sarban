# PAYM-17589 fix the failing local npm run test:e2e in payment-sdk-workspaces

category: C
permissions: auto
model: sonnet
effort: medium

Ticket: PAYM-17589. Plan doc (created by step 1): `docs/tickets/paym/paym-17589-e2e-local-failures.md`.
Context dump (read first, every step): `docs/tickets/paym/paym-17589-thread-dump-2026-09-16.md`, section 4.
Run with `./cb chain docs/prompts/paym-17589-2026-09-16-e2e-fix-prompt.md --stop-on-fail`.

Why this chain exists: `npm run test:e2e` in `repos/payment-sdk-workspaces` (branch
`feat/PAYM-17589-e2e-tests`, PR 492) gives 127 passed, 55 failed, 2 skipped locally while CI at the
same head is green. 54 failures are the whole pay-by-link project hitting `https://localhost:3000`
while two unrelated dev servers hold that port and `reuseExistingServer` trusts them. One failure is
a Stripe Payment Element load flake under parallel load. The dump has the evidence. This chain makes
the suite immune to the port collision, fixes the flake, and opens a PR into the PR 492 branch.

Rules that apply to every step (restated inside each step because agents cannot read this zone):
- Never kill a process this step did not start. The servers on port 3000 belong to someone else.
  Make the suite not depend on that port instead.
- Never merge a PR, never transition Jira, never write to LaunchDarkly, never post to Slack or Jira.
- Work in `repos/payment-sdk-workspaces` on a new branch off the current head of
  `feat/PAYM-17589-e2e-tests`. Do not touch other repos. Do not edit `packages/e2e-tests/.env`; edit
  `.env.example` if a new variable is added.
- `npm`, `npx`, `playwright`, `gh`, `git push`, `git fetch` and `curl` run with the Bash sandbox
  disabled. Prefix every `gh` call with `GH_TOKEN=$(gh auth token --user andrew-s-faulkner)`.
- Commit messages: `type(e2e): PAYM-17589 description`, lines under 100 characters,
  `Co-Authored-By: Claude <noreply@anthropic.com>` trailer. Never `--no-verify`.
- Plain English, short sentences, no em dashes (use " - ").
- `docs/tickets/` is gitignored in ai-workspace; stage docs there with `git add -f`.

## Step 1 Reproduce and pin the failure set

model: sonnet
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

Ticket PAYM-17589. Plan doc: `docs/tickets/paym/paym-17589-e2e-local-failures.md`. It does not exist
yet; this step creates it. Read `docs/tickets/paym/paym-17589-thread-dump-2026-09-16.md` section 4
in full first. It records the previous run, the two processes on port 3000, and the flake evidence.
Confirm it rather than re-deriving it.

Rules: never kill a process you did not start; the port 3000 servers stay. Never merge, never
transition Jira, never write LaunchDarkly, never post. Do not edit anything in this step. `npm`,
`npx`, `lsof` and `curl` run with the sandbox disabled. Plain English, no em dashes.

### Task

1. In `repos/payment-sdk-workspaces`: confirm the branch is `feat/PAYM-17589-e2e-tests`, the tree is
   clean (`git status --porcelain` empty) and `git fetch origin` shows the head equals
   `origin/feat/PAYM-17589-e2e-tests`. If the tree is dirty, stop and report; do not stash.
2. Record what holds the ports: `lsof -nP -iTCP -sTCP:LISTEN | grep -E ':(3000|3105|3106)\b'` and
   `ps -o pid,ppid,lstart,command -p <pids>`. Then `curl -s -o /dev/null -w '%{http_code}' http://localhost:3000/`
   and `curl -sk -o /dev/null -w '%{http_code}' https://localhost:3000/`. Write down which is HTTP
   and which fails TLS.
3. Run the suite once: `npm run test:e2e 2>&1 | tee tmp/handoffs/paym-17589-e2e-run-step1.log`
   from the workspace root (`cd repos/payment-sdk-workspaces && npm run test:e2e`, tee to the
   ai-workspace `tmp/handoffs/` path). Record the totals line and group every failure by its first
   error line. Expected groups: `net::ERR_SSL_PROTOCOL_ERROR at https://localhost:3000` for the
   pay-by-link project, and `Unhandled payment Element loaderror` plus a 15 s visibility timeout for
   `tests/payment-sdk/boot-settings.spec.ts:424`. Anything else is new: record it with its error.
4. Measure the flake: from `packages/e2e-tests`,
   `npx playwright test tests/payment-sdk/boot-settings.spec.ts:424 --project=payment-sdk --repeat-each=3 --reporter=list`
   (expected 3/3 pass), then the whole project under load,
   `npx playwright test --project=payment-sdk --repeat-each=2 --reporter=list`, and record how many
   times the 424 test and any other Stripe Payment Element test fail. Save both logs under
   `tmp/handoffs/`.
5. Read these files so the plan names the exact places to change: `packages/e2e-tests/playwright.config.ts`
   (`PBL_PORT`, `webServer`, `reuseExistingServer`), `packages/e2e-tests/src/globalSetup.ts` (the
   mock API fail-fast probe on `/__e2e/info`), `packages/e2e-tests/src/pages/PayByLinkApp.ts`,
   every `tests/pay-by-link/*.spec.ts` with a hardcoded `https://localhost:3000`
   (`grep -rn 'localhost:3000' packages/e2e-tests`), `packages/pay-by-link/rsbuild.config.ts`
   (`server.port` from `DEV_PORT`, `pluginBasicSsl`), `packages/e2e-tests/README.md` "Ports",
   `packages/e2e-tests/.env.example`, and `tests/payment-sdk/boot-settings.spec.ts` lines 380-450
   (the "Stripe Payment Element gating" describe) plus `harness/payment-sdk/beng-harness.tsx` for
   how the Payment Element reports load and errors.

### Deliverable

Create `docs/tickets/paym/paym-17589-e2e-local-failures.md` with: the run totals; a table of failure
groups (count, first error line, spec files, cause); the port owners table; the flake measurements;
and a "Fix plan" section that step 2 follows. Unless your evidence contradicts the dump, the plan is:

- A. Dedicated PBL preview port. `PBL_PORT = Number(process.env.E2E_PBL_PORT) || 3106` in
  `playwright.config.ts`; the webServer command becomes `npx rsbuild preview --port <PBL_PORT>`
  (confirm from `npx rsbuild preview --help` that `--port` is honoured over `server.port`); one
  exported helper (for example `pblUrl(path)` in `src/urlHosts.ts` or a new `src/pblBase.ts`)
  replaces every hardcoded `https://localhost:3000`; the pay-by-link project keeps `baseURL` in step
  with it. README ports table and `.env.example` gain the new port and variable. 3001 and 3003 are
  reserved in the README; do not take them without saying why.
- B. Fail fast on a foreign PBL server. Extend `src/globalSetup.ts`: probe
  `https://127.0.0.1:<PBL_PORT>/` with certificate checks off. If nothing answers, return (Playwright
  starts the preview). If it answers but not over TLS, or the body lacks a marker that only the PBL
  build has (pick one from `packages/pay-by-link/build/index.html`, for example the title or a build
  info define), throw with a message naming the port, what answered, and `E2E_PBL_PORT` as the
  escape hatch. Mirror the wording of the existing mock API check.
- C. The Stripe Payment Element flake. Choose from: `test.describe.configure({ mode: 'serial' })`
  on the gating describe (it loads Stripe's real script); waiting on the Payment Element's own ready
  signal exposed by the harness instead of a fixed 15 s; a single retry of the flag flip on
  `loaderror`. Do not allowlist the `loaderror` console error. Pick the smallest change your
  measurements justify and say why.

Append the preamble status block. Final message: totals, groups, flake counts, and the chosen plan.

-----[NEXT_PROMPT]-----

## Step 2 Implement the port isolation, the fail-fast probe and the flake fix

model: sonnet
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

Ticket PAYM-17589. Plan doc: `docs/tickets/paym/paym-17589-e2e-local-failures.md`. Read it in full,
then `docs/tickets/paym/paym-17589-thread-dump-2026-09-16.md` section 4. Follow the plan doc's
"Fix plan" section; where it and this prompt differ, the plan doc wins because it has the
measurements.

Rules: never kill a process you did not start. Never merge, never transition Jira, never write
LaunchDarkly, never post. Only `repos/payment-sdk-workspaces` changes, only under
`packages/e2e-tests/` (plus its README and `.env.example`); do not edit `packages/pay-by-link` or
any shipped package. Do not edit `packages/e2e-tests/.env`. `npm`, `npx`, `playwright` and `git`
network commands run with the sandbox disabled. Commit messages `type(e2e): PAYM-17589 ...`, lines
under 100 characters, `Co-Authored-By: Claude <noreply@anthropic.com>` trailer, never `--no-verify`.
Plain English, no em dashes.

### Task

1. Branch. In `repos/payment-sdk-workspaces`, confirm a clean tree on `feat/PAYM-17589-e2e-tests`
   at `origin/feat/PAYM-17589-e2e-tests`. Create `fix/PAYM-17589-e2e-pbl-port-and-spe-flake` from
   it and check it out. If the tree is dirty, stop and report.
2. Implement A (dedicated port), B (fail-fast probe) and C (flake fix) exactly as the plan doc
   specifies. Keep `reuseExistingServer: !isCI` unless the plan doc says otherwise: it is what makes
   the mock API reusable between local runs, and B is the guard that makes it safe. Keep CI
   behaviour identical: `workers: 1`, no reuse, and the new port must be free on the runner.
3. Update `packages/e2e-tests/README.md` ("Ports" table and the tier 1 run notes: what happens when
   the port is taken, and `E2E_PBL_PORT`) and `.env.example`.
4. Gates, from `packages/e2e-tests` unless noted, sandbox disabled:
   - `npm run lint` and, if the package has one, `npm run lint:ts` (use the package's own scripts,
     no extra flags);
   - `npm run test:e2e` from the repo root, twice, both fully green apart from the 2 documented
     skips, with the port 3000 servers still running;
   - `npx playwright test --project=payment-sdk --repeat-each=2 --reporter=list` with no failure of
     the Payment Element tests;
   - the probe: start a throwaway plain HTTP server on the new port
     (`python3 -m http.server <PBL_PORT>` in the background), run
     `npx playwright test --project=pay-by-link --reporter=list` and confirm it fails fast with your
     message before any test runs, then stop that server (you started it, so you may) and confirm the
     suite runs again;
   - `E2E_PBL_PORT=3107 npm run test:e2e` once, to prove the override works.
   Save each log under the ai-workspace `tmp/handoffs/` with a `paym-17589-e2e-step2-` prefix.
5. Commit in two or three commits: the port and URL helper change, the probe, the flake fix (plus
   docs in whichever commit they belong to). Push the branch with
   `git push -u origin fix/PAYM-17589-e2e-pbl-port-and-spe-flake`. Then check out
   `feat/PAYM-17589-e2e-tests` again so the checkout is left as it was found, and run
   `git status --porcelain` to confirm it is clean.

Append the preamble status block with the gate results (pass or fail per gate, with the totals
lines). Final message: branch, commit hashes, gate results, anything you deviated from in the plan.

-----[NEXT_PROMPT]-----

## Step 3 Open the PR into the PR 492 branch, watch CI, record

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

Ticket PAYM-17589. Plan doc: `docs/tickets/paym/paym-17589-e2e-local-failures.md`. Read it in full,
including step 2's status block.

Rules: never merge. Never transition Jira, never write LaunchDarkly, never post to Slack or Jira.
`gh`, `git fetch` and `git push` run with the sandbox disabled, prefixed with
`GH_TOKEN=$(gh auth token --user andrew-s-faulkner)`. Do not kill any process you did not start.
Plain English, no em dashes.

### Task

1. Verify the branch: `git -C repos/payment-sdk-workspaces fetch origin` and confirm
   `origin/fix/PAYM-17589-e2e-pbl-port-and-spe-flake` exists and contains step 2's commits. If not,
   stop and report.
2. Open the PR with the `/create-pr` skill from `repos/payment-sdk-workspaces` with that branch
   checked out in a way that does not disturb the main checkout: either run the skill against the
   branch name, or check the branch out, run the skill, and check `feat/PAYM-17589-e2e-tests` back
   out afterwards. **Base branch: `feat/PAYM-17589-e2e-tests`**, not `main`, so the fix lands inside
   PR 492. Title `fix(e2e): PAYM-17589 isolate the PBL preview port and steady the Payment Element
   test`. Body: two-sentence summary (local runs failed because port 3000 was taken and
   `reuseExistingServer` trusted it; one Stripe Payment Element test flaked under parallel load), a
   short Changes list, how to test (the gates from step 2, including the deliberate-collision
   probe), links to PAYM-17589 and PR 492. Under 2,000 characters.
3. Watch the checks with `gh pr checks <number> --repo cloudbeds/payment-sdk-workspaces --watch`
   (sandbox disabled). If the `E2E tests` job fails, read the log, fix on the branch, push, and
   watch again, up to three rounds. Do not merge.
4. Write `tmp/handoffs/paym-17589-e2e-fix-summary-2026-09-16.md`: PR URL, base branch, commits,
   before and after totals (127 passed / 55 failed / 2 skipped to the green numbers), the port and
   variable chosen, the flake fix chosen, the note that the port 3000 servers (PIDs and owners from
   the plan doc) were left running, and one line saying PR 492's description could mention the new
   port. First line: "Not posted; Andrew posts."
5. Append the preamble status block to the plan doc, then from the workspace root stage with
   `git add -f` only `docs/tickets/paym/paym-17589-e2e-local-failures.md`,
   `docs/tickets/paym/paym-17589-thread-dump-2026-09-16.md` and
   `docs/prompts/paym-17589-2026-09-16-e2e-fix-prompt.md`, and commit with
   `docs: PAYM-17589 local e2e failure plan and thread dump`. Do not push ai-workspace. Run
   `git show --stat HEAD` and paste the file list into the final message.

Final message: PR URL and check state, before and after totals, commit hash and file list, handoff
path.
