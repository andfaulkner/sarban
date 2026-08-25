# PAYM-17463: Payment SDK falls back to production URLs when mapping service fails

**Jira:** https://cloudbeds.atlassian.net/browse/PAYM-17463
**Type:** Bug
**Assignee:** Andrew Faulkner
**Investigation:** `docs/investigations/beng-staging-payment-failure-20260825.md`

## Context

On 2026-08-25, all booking engine payment popups on staging failed with a generic
"Error Completing Reservation" modal, on both `us1` and `us2` staging islands, across
all properties tested (177070, 20714336047283 / Taco House). Root cause: the staging
mapping service's Redis lost its property-to-island data (~00:30-01:00 UTC Aug 25,
externally caused, self-healing via Kafka CDC replay from Confluent topics) and started
returning 404 for every property lookup.

Error chain:

1. Payment SDK calls the mapping service to resolve the property's island URL:
   `GET api.cloudbeds-stage.com/mapping/v1.0/mfd/property?id=<propertyId>` -> 404.
2. SDK falls back to hardcoded `DefaultMappingUrls` in `useMappingService.ts`
   (`baseUrl: 'https://hotels.cloudbeds.com'`, `apiUrl: 'https://api.cloudbeds.com'` -
   PRODUCTION), regardless of the actual `env`.
3. SDK calls payment settings on production using the staging `payment_hash` (Bearer
   token) -> `"Entity not found"` (production PCS has no record of the staging property).
4. `onError` fires -> popup posts `cb-bookingengine-payment-error` to the parent -> user
   sees the generic error modal, looping continuously.

### Why a static per-env fallback doesn't work either

The mapping service exists because property-to-island assignment is not statically
knowable. A stage-wide fallback (e.g. `hotels.cloudbeds-stage.com`) would have "fixed"
property 177070 (us1) in this incident but still broken 20714336047283 (us2), because
us1-stage PCS does not know us2-stage properties.

### Why fail-loud, not another fallback

`env` **is** knowable - it's a prop the integrator already passes into `PaymentElement`,
and the SDK already keys `MappingServiceUrl` off it. The current fallback ignores that
and sends a staging Bearer token to production - a guess that is always wrong for
non-prod and leaks staging credentials cross-environment. Removing it makes no new
assumption; it removes one. Precedent: AMP-4274 / AMP-4275 made the identical
"env-aware fallback + fail loud" change in `amplify-common` after the same root cause
was diagnosed there.

## Implementation spec (authoritative - copied from the investigation doc's "Fix decision")

### Fix decision

- **The environment IS knowable even though the island is not.** `env` is a prop the
  integrator passes into `PaymentElement`, and the SDK already trusts it to pick which
  mapping service to call (`MappingServiceUrl` is env-keyed). The current fallback ignores
  that and sends a staging Bearer token (`payment_hash`) to production - a guess that is
  *always* wrong for non-prod and leaks staging credentials cross-environment. Removing it
  makes no assumption; it removes one.
- **Fail loudly instead of guessing.** When the mapping service fails and no
  integrator-supplied override exists, the SDK must surface a clear error ("cannot resolve
  property island URLs") through the existing `onError` path - not silently call the wrong
  environment and produce a misleading "Entity not found". Precedent: AMP-4275 made the
  identical change in amplify-common ("env-aware fallback + fail loud") after AMP-4274.
- **Prod keeps its existing fallback for now** (behavior-preserving; main-island prod is
  the common case and same-environment - it has masked short prod mapping outages before,
  e.g. May 2025). Flag in the PR for reviewers to decide whether prod should also fail loud.
- **The localStorage override stays** as the explicit escape hatch.
- **Follow-up (separate ticket): integrator-supplied baseUrl.** The booking engine popup
  never needed the mapping service - it is same-origin with a page that was already
  resolved by island-aware routing, so `window.location.origin` is the correct baseUrl by
  construction, and the main page already resolves URLs via `getExternalPaymentBaseUrl()`.
  Adding an optional `baseUrl`/`apiUrl` init prop lets consumers that already know their
  island pass it down; the mapping service remains the resolver for consumers that don't.
  (Not in scope for this ticket.)

### Concrete implementation requirements (for Step 2)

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

1. localStorage override present -> mapping service never called, override returned.
2. Mapping success -> returned URLs set (including the `apiUrl.replace('us2.', '')`
   behavior).
3. Mapping failure, `env: 'stage'`, no override -> error state, and it must assert that
   NO production URL (`cloudbeds.com` without `-stage`) is ever set.
4. Mapping failure, `env: 'prod'` -> existing `DefaultMappingUrls` fallback preserved.
5. `env: 'local'` -> local defaults, no network call.

**Process:**

- Check `git status` in `repos/payment-sdk-workspaces` first. If the checkout is dirty
  or on a feature branch, do not disturb it - create a git worktree off `origin/main`
  instead (child-repo worktrees are allowed; never worktree the top-level ai-workspace).
- Branch from `main` (per `.claude/base-branches.txt`): `fix/PAYM-17463-mapping-fail-loud`.
- Run the repo's gates in one pass and fix until green before any push: prettier
  (`npm run prettier:fix`), lint (`npm run lint`), and the payment-sdk tests
  (`npm run test:payment-sdk`). Run npm outside the sandbox.
- Commit message: `fix(sdk): PAYM-17463 fail loudly when mapping service is unavailable`
  (conventional commits, lines under 100 chars). No Claude/Anthropic references in the
  message body or PR body - but DO keep the
  `Co-Authored-By: Claude <noreply@anthropic.com>` trailer as a separate paragraph.
  Only commit files changed for this fix; never `git add` blindly.
- Open the PR with the `/create-pr` skill, base `main`. PR body must include: the
  incident one-liner with the investigation doc reference, why fail-loud (a static
  fallback cannot resolve islands - that is the mapping service's job; but
  cross-environment fallback is always wrong for non-prod and leaks staging tokens to
  prod), the AMP-4275 precedent, and an explicit reviewer question: "should prod also
  fail loud instead of keeping the main-island fallback?" Link the Jira ticket
  (PAYM-17463).
- Watch the PR checks; fix legitimate failures (the `/fix-pr-checks` skill may help).
  Do NOT merge. Update the Jira ticket with the PR link (a comment via REST is fine);
  do not transition the ticket status.

## Status — 2026-08-25 — step 1: Jira ticket + plan doc

- Created **PAYM-17463** (Bug, project PAYM) via Jira REST API. Assigned to Andrew
  Faulkner. Responsibility field set to "Payment Processing" (required field on this
  project's Bug screen). Status left untouched (Product Definition) - not transitioned,
  per workspace rule against auto-closing/transitioning tickets.
- Verified via `GET /rest/api/3/issue/PAYM-17463`: summary, assignee, and issue type
  all correct.
- Created this ticket doc as the chain's plan doc going forward, with the fix decision
  and concrete implementation requirements copied in verbatim from the investigation
  doc plus the chain prompt, so step 2 has one authoritative source.
- Next (step 2): implement the fail-loud fix in
  `repos/payment-sdk-workspaces/packages/payment-sdk/src/queries/useMappingService.ts`,
  add/extend tests, open a PR against `main`, and update the Jira ticket with the PR
  link (no status transition).

## Status — 2026-08-25 — step 2: implementation + PR

- `repos/payment-sdk-workspaces` was clean on `main`, up to date with `origin/main`
  (`7703ab4f`) - branched directly, no worktree needed.
- Branch: `fix/PAYM-17463-mapping-fail-loud`.
- **Code**: `packages/payment-sdk/src/queries/useMappingService.ts` - on a mapping
  failure, the localStorage override (now requiring both `__paym_sdk_base_url` and
  `__paym_sdk_api_url`, matching the short-circuit check) and the `prod`
  `DefaultMappingUrls` fallback are unchanged; for `stage`/`dev` with no override, the
  hook now sets an `error` string instead of resolving fallback URLs or leaving
  `loading` stuck forever.
  - `packages/payment-sdk/src/components/payment-element/PaymentElement.tsx` - added
    an effect that fires `onError` with the mapping error (same path `settingsErrors`
    uses), and a render guard that shows `FailedToLoad` immediately on a mapping error
    (checked ahead of `isSettingsLoading`, since `usePaymentElementSettingsV2` never
    fires without a resolved `baseUrl` and would otherwise spin forever).
  - `packages/payment-sdk/src/@types/index.ts` - added `MappingServiceHookResult` type
    for the hook's return shape.
- **Tests**: new `packages/payment-sdk/src/queries/__tests__/useMappingService.spec.ts`,
  covering all 5 required cases (localStorage override short-circuit, mapping success
  incl. `us2.` stripping, stage failure with no override -> error + asserts no
  production URL is ever set, prod failure -> fallback preserved, `local` env -> no
  network call). 5/5 pass.
- **Gates** (run outside the sandbox per repo convention): `npm run prettier:fix`
  (reformatted 3 unrelated pre-existing drift files in `payment-tokenization/demo/` -
  reverted, out of scope for this fix), `npm run lint` (clean on all 4 changed files),
  `npm run test:payment-sdk` (189 passed, 1 pre-existing unrelated skip, 24 suites).
- Committed only the 4 files changed for this fix (never `git add`-ed blindly):
  `fix(sdk): PAYM-17463 fail loudly when mapping service is unavailable`, with the
  `Co-Authored-By: Claude <noreply@anthropic.com>` trailer.
- Opened **PR #484**: https://github.com/cloudbeds/payment-sdk-workspaces/pull/484
  (base `main`). Body includes the incident summary + investigation doc link, the
  why-fail-loud reasoning, the AMP-4274/AMP-4275 precedent, and the explicit reviewer
  question on whether prod should also fail loud.
  - Verified live via `gh pr view 484`: `state: OPEN`, `mergeable: MERGEABLE`.
  - All 10 CI checks passed (build, lint, both test matrices, CodeQL/Analyze x2,
    Greptile Review, AI PR review, commit-message validation). No fixes were needed.
- Added a Jira comment on PAYM-17463 linking PR #484 via REST API (comment id 522099).
  Verified ticket status is still **Product Definition** - not transitioned, per
  workspace rule against auto-closing/transitioning tickets. PR was **not** merged.
- Nothing further queued in this chain. Outstanding: human review/approval of PR #484,
  in particular the reviewer question about prod's fallback; the separate follow-up
  ticket for integrator-supplied `baseUrl` (noted in the investigation doc, out of
  scope here); and escalation to mapping-service owners/infra (also out of scope for
  this ticket, per the investigation doc's recommended actions).
