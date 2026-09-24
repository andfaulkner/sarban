# Chain: Payment SDK - fail loudly when mapping service is unavailable

Context: on 2026-08-25 the staging mapping service lost its Redis data and returned 404
for every property. The payment SDK silently fell back to hardcoded PRODUCTION URLs and
sent staging Bearer tokens to prod, breaking every booking engine payment flow on staging
(both us1 and us2) with a misleading "Entity not found". Full analysis and the agreed fix
design: `docs/investigations/beng-staging-payment-failure-20260825.md` (see "Fix decision"
section - it is the spec; do not re-litigate it).

## Step 1: Create the Jira ticket and ticket doc

model: sonnet
effort: medium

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

**Task:** Read `docs/investigations/beng-staging-payment-failure-20260825.md` in full
(especially the "Follow-up Investigation" and "Fix decision" sections). Then:

1. Create a Jira **Bug** in project **PAYM** via the Jira REST API (credentials are in
   the workspace `.env`; do NOT run gh/git-config/npm-install inside the sandbox).
   - Summary: `Payment SDK falls back to production URLs when mapping service fails`
   - Description: symptom (staging BENG payments broken on all islands when the staging
     mapping service lost its data), the error chain (mapping 404 → hardcoded
     `DefaultMappingUrls` prod fallback in `useMappingService.ts` → staging
     `payment_hash` sent to `hotels.cloudbeds.com` → "Entity not found"), why the
     fallback is always wrong for non-prod (cross-environment; also a credential leak),
     and the agreed fix: fail loudly for non-prod when mapping fails and no localStorage
     override exists; keep prod fallback behavior-preserving; keep the localStorage
     escape hatch. Reference AMP-4274 / AMP-4275 as precedent for the identical fix in
     amplify-common. Link the investigation doc path.
   - Assign to Andrew Faulkner. Leave status alone (do not transition; per workspace
     rule, tickets are never auto-closed and human-witnessed testing gates In Review).
2. Create the ticket doc `docs/tickets/paym/paym-<NUMBER>-psdk-mapping-fail-loud.md`
   (dash-case, lowercase project code, numeric ticket number) containing: the ticket id
   and link, a condensed version of the context above, and the **implementation spec**
   copied faithfully from the investigation doc's "Fix decision" section plus the
   concrete requirements listed in Step 2 below (copy them in, so Step 2's agent has one
   authoritative doc). This doc is the chain's plan doc from here on.

## Step 2: Implement the fail-loud fix, tests, and PR

model: sonnet
effort: high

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

**Task:** Read the ticket doc created by Step 1
(`docs/tickets/paym/paym-*-psdk-mapping-fail-loud.md`) and the investigation doc it
references. Then implement in `repos/payment-sdk-workspaces`:

**Code change** - `packages/payment-sdk/src/queries/useMappingService.ts`:

- Keep the localStorage short-circuit (lines ~47-53) and the `local` env defaults
  (`localMappingServiceDefaults`) exactly as they are.
- In the failure path (mapping call failed / returned null, `useMappingService` catch):
  - If a localStorage override supplies a value, keep using it (current behavior).
  - Else if `env === 'prod'`: keep the existing `DefaultMappingUrls` fallback unchanged.
  - Else (`stage` / `dev`): do NOT set any URLs. Put the hook into an explicit error
    state instead of resolving with fallback URLs or spinning forever in `loading`.
- Trace how `PaymentElement.tsx` (and any other consumer) uses `useMappingService`'s
  return value, and wire the new error state so it surfaces through the SDK's existing
  error path (the same `onError` flow that `settingsErrors` uses), with a distinct,
  actionable message - e.g.
  `Mapping service unavailable: could not resolve island URLs for property <id> (env: <env>)`.
  It must be distinguishable from the settings-fetch "Entity not found" error. Log it
  via the existing `createLogLocal` logger. The change must not alter the success path
  or the prod fallback path.

**Tests** - `packages/payment-sdk/src/queries/__tests__/useMappingService.spec.ts`
(extend if it exists, create otherwise), covering at minimum:

1. localStorage override present → mapping service never called, override returned.
2. Mapping success → returned URLs set (including the `apiUrl.replace('us2.', '')`
   behavior).
3. Mapping failure, `env: 'stage'`, no override → error state, and it must assert that
   NO production URL (`cloudbeds.com` without `-stage`) is ever set.
4. Mapping failure, `env: 'prod'` → existing `DefaultMappingUrls` fallback preserved.
5. `env: 'local'` → local defaults, no network call.

**Process:**

- Check `git status` in `repos/payment-sdk-workspaces` first. If the checkout is dirty
  or on a feature branch, do not disturb it - create a git worktree off `origin/main`
  instead (child-repo worktrees are allowed; never worktree the top-level ai-workspace).
- Branch from `main` (per `.claude/base-branches.txt`): `fix/PAYM-<NUMBER>-mapping-fail-loud`.
- Run the repo's gates in one pass and fix until green before any push: prettier
  (`npm run prettier:fix`), lint (`npm run lint`), and the payment-sdk tests
  (`npm run test:payment-sdk`). Run npm outside the sandbox.
- Commit message: `fix(sdk): PAYM-<NUMBER> fail loudly when mapping service is unavailable`
  (conventional commits, lines under 100 chars). No Claude/Anthropic references in the
  message body or PR body (repo rule) - but DO keep the
  `Co-Authored-By: Claude <noreply@anthropic.com>` trailer as a separate paragraph
  (workspace rule; established precedent in this repo's history). Only commit files you
  changed for this fix; never `git add` blindly.
- Open the PR with the `/create-pr` skill, base `main`. PR body must include: the
  incident one-liner with the investigation doc reference, why fail-loud (a static
  fallback cannot resolve islands - that is the mapping service's job; but
  cross-environment fallback is always wrong for non-prod and leaks staging tokens to
  prod), the AMP-4275 precedent, and an explicit reviewer question: "should prod also
  fail loud instead of keeping the main-island fallback?" Link the Jira ticket.
- Watch the PR checks; fix legitimate failures (the `/fix-pr-checks` skill may help).
  Do NOT merge. Update the Jira ticket with the PR link (a comment via REST is fine);
  do not transition the ticket status.
