# PAYM-17589 - review PR 493: needed, correct, consequences, tickets

Standalone prompt (no chain delimiters). Recommended run: `model: opus`, `effort: high`
(`./cb bg C "PR 493 review" "$(cat docs/prompts/paym-17589-2026-09-10-pr493-review-prompt.md)"`
or `claude --bg --model opus`). Read-only on code, GitHub and Jira; the output is one doc.

---

Review https://github.com/cloudbeds/payment-sdk-workspaces/pull/493/changes (branch
`fix/PAYM-17589-sdk-tokenization-behaviour-fixes`, base `main`). It carries five commits split out of
PR 492: three `fix(sdk)`, one `fix(pt)`, one `test(pt)`. You are deciding whether each change is
needed, whether it is correct, what it changes for consumers, and whether Jira tickets should exist
for them. You are not changing code, commenting on the PR, or creating tickets.

Read first, in this order:

1. `docs/tickets/paym/paym-17589-knowledge-dump.md` (sections 1, 6, 7 matter most).
2. `tmp/handoffs/paym-17589-thread-context-2026-09-10.md` if present (how the split was made and the
   misplaced-hunk defect that was caught; check that the final branch does not have it).
3. `docs/tickets/paym/paym-17589-pr492-validation.md`, step 3 (teeth check: which tier 1 e2e test
   guards each fix) and step 6 (the split).
4. `docs/tickets/paym/paym-17589-e2e-review-and-improvements.md`, section 3.6 (product findings
   that were deliberately not fixed, so you can tell fixes from scope creep).

Then get the code (sandbox disabled for network): `git -C repos/payment-sdk-workspaces fetch origin`
and a scratch worktree `git -C repos/payment-sdk-workspaces worktree add --detach /tmp/psw-493
origin/fix/PAYM-17589-sdk-tokenization-behaviour-fixes`. Do not touch the main checkout. Remove the
worktree when done. Use `gh pr view 493 --repo cloudbeds/payment-sdk-workspaces --json ...` and
`gh pr diff 493` for the live diff and any reviewer comments already posted.

For each of the five commits do all four parts:

**A. Is it needed?** State the bug or gap the change fixes, in one or two sentences, and the
evidence: the failing behaviour a consumer would see, and which tier 1 e2e test in PR 492 fails when
the change is reverted (from the validation doc, verify the test exists on the 492 branch). Then look
at the real consumers and say whether any of them would ever hit the path:
- payment-sdk consumers: `repos/bookingengine-front` (`src/view-layer/components/Payment/PaymentComponent.tsx`,
  `PaymentProcessor.tsx`, `src/business-layer/utils/payment.ts`), `repos/payment-sdk-workspaces/packages/pay-by-link`
  (`src/view-layer/components/forms/Form.tsx`), `packages/payment-element-webcomponent`.
- payment-tokenization consumers: `repos/mfd-core/src/components/CreditCards/CardForm.vue`
  (mounts with `apiToken` from `getAccessToken()`), `repos/mfd-common/src/components/CardTokenizationComponent`,
  and payment-sdk's own `TokenexCardForm`.
If a consumer awaits `submit()`, passes `pm`/`payMethod`, reads `paymentMethod`, relies on the
production fallback hosts, or passes `onAuthExpired`/`validateOnBlur`, cite the file and line.
Verdict per change: needed / needed but could be smaller / not needed, with the reason.

**B. Is it correct?** Read the full function around each hunk, not just the diff. Specific things to
check and answer explicitly:
- `useMappingService.ts`: the `EnvType` union covers every `env` value callers pass (`prod`, `stage`,
  `dev`, `local`; check the SDK's `env` prop type and BEng's value); `dev` mapping to stage hosts is
  intended; the `|| DefaultMappingUrls.prod` fallback cannot mask a typo; localStorage overrides still
  win; no behaviour change when the mapping call succeeds.
- `CreditCardForm.tsx`: the three new `submitPromiseResolve.current({ success: false, ... })` calls
  sit before each `return;` (not after, and not duplicated); `onError` still fires; the resolve happens
  at most once per submit; the `errors` keys match what BEng/PBL read; the `t(...)` keys exist in the
  SDK's translations.
- `BankForm.tsx`: the prop rename `pm` -> `payMethod` matches what the registry/parent actually passes
  (grep `payMethod=` and `pm=` in payment-sdk); `return handleSubmit(...)()` returns a promise the
  imperative `submit()` awaits; nothing else destructured `pm`.
- `useGateway.ts` and `@types/gateway.ts`: a 401 is thrown from inside `fetchGatewayConfig`'s try and
  re-thrown by its catch, reaches the effect's `.catch`, calls `onAuthExpiredRef.current` exactly
  once, and still sets the load error; a 404 still yields `{}`; non-401 failures behave as before;
  the ref is written from `useLayoutEffect` (say in one sentence why that beats `useEffect` here and
  whether it matters in practice); `onAuthExpired` is optional in `UseGatewayParams` so existing
  callers compile.
- `CardTokenForm.tsx` and `PaymentCardForm.tsx`: `onAuthExpired` is destructured from props and passed
  to `useGateway` (not inside a comment, not shadowed); `validateOnBlur={props.validateOnBlur ?? true}`
  preserves the old default for callers that never passed it; the prop exists on the public props
  type so MFD can pass it.
- `useGateway.spec.ts`: the three new tests would fail against `main`'s hook (the type lacks
  `onAuthExpired`, so they do not compile; confirm) and they assert the behaviours above, not
  implementation details; no test relies on timers or ordering that could flake.
Also run, in the worktree (sandbox disabled): `npm ci`, `npx turbo run build --filter=@cloudbeds/payment-sdk --filter=@cloudbeds/payment-tokenization`,
`npx jest --ci` in `packages/payment-sdk` and `packages/payment-tokenization`, `./psw pac`,
`npm run lint:check`. Report counts. Expect three prettier warnings on pre-existing
`packages/payment-tokenization/demo` files that this PR does not touch.
Verdict per change: correct / correct with a nit / wrong, and the exact fix if wrong.

**C. Quick list.** One table, one row per change: what changed (one line), who sees it (BEng, PBL,
MFD folio, PEW), consequence when it ships (what a user or consumer now experiences), risk if it is
wrong, and whether a consumer needs a version bump to get it (payment-sdk and payment-tokenization
are published manually via `workflow_dispatch`; BEng pins `@cloudbeds/payment-sdk`; PBL bundles the
workspace SDK on its own release).

**D. Jira.** For each change decide: track under PAYM-17589 only, needs its own ticket, or belongs in
a consolidated ticket with others. Reasoning to use: whether the fix is user-visible on its own,
whether a different team owns the consumer (BEng, MFD folio), whether release notes or QA need a
line for it, and whether it already has a ticket (PAYM-17463 covers the mapping fallback; check with
`curl -s -u "$JIRA_EMAIL:$JIRA_API_TOKEN" "https://cloudbeds.atlassian.net/rest/api/3/issue/PAYM-17463"`
using the two variables parsed from the ai-workspace `.env`; never print the token). For every
ticket you recommend, draft the title and a short description in plain English so Andrew can paste
it. Do not create tickets. Also say whether the PBL v3 decline bug (not in this PR) should get a
ticket now, since it is the one product bug the suites found that nobody has fixed.

Write everything to `docs/tickets/paym/paym-17589-pr493-review.md` with sections A-D per commit,
the table from C, the ticket proposals from D, and a one-paragraph overall verdict: merge as is, merge
after nits, or hold, and why. Plain English, short sentences, no em dashes, no Claude or Anthropic
mentions. Commit the doc in ai-workspace with `git add -f docs/tickets/paym/paym-17589-pr493-review.md`
and message `docs: PAYM-17589 review of PR 493 changes` with the trailer
`Co-Authored-By: Claude <noreply@anthropic.com>`. End with a message of at most 200 words: the
verdict, anything wrong, and the tickets you recommend.

Rules: read-only on both repos apart from the doc; no PR comments, no Jira writes, no LaunchDarkly
access; sandbox disabled only for `gh`, `git fetch`, `npm ci`, the Jira `curl`, and the turbo build.
