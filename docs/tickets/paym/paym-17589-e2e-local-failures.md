# PAYM-17589 - local `npm run test:e2e` failures

Investigation only, no code changed. Confirms and extends the findings in
`docs/tickets/paym/paym-17589-thread-dump-2026-09-16.md` section 4 with a fresh run
(2026-09-16, `repos/payment-sdk-workspaces` on `feat/PAYM-17589-e2e-tests` at `714aa02f`,
clean, equal to `origin/feat/PAYM-17589-e2e-tests`).

## Run totals

`npm run test:e2e` from the workspace root: **128 passed, 54 failed, 2 skipped** in 33.7s
(184 tests total). Log: `tmp/handoffs/paym-17589-e2e-run-step1.log`.

This run's `boot-settings.spec.ts:424` passed - it is a flake, not a deterministic failure (see
Flake measurements below). The prior run recorded in the thread dump had 127/55/2, with that same
test as the extra failure.

## Failure groups

| Count | First error line | Spec files | Cause |
| --- | --- | --- | --- |
| 54 | `page.goto: net::ERR_SSL_PROTOCOL_ERROR at https://localhost:3000/...` | every spec in `tests/pay-by-link/` (a11y, card-success, conv-fee-voucher, declined-pending-expired, errors, flags, load, mobile, smoke, status-gates, terms) | Port 3000 held by a foreign server (see below); tests request HTTPS, get plain HTTP |
| 0-1 (flaky) | `#stripe-payment-element iframe not visible within 15000ms` + console error `Unhandled payment Element loaderror {error: Object}` | `tests/payment-sdk/boot-settings.spec.ts:424` | Real Stripe Payment Element occasionally fails to load under parallel local worker load |

No new failure groups beyond what the thread dump predicted.

## Port owners table

| Port | PID | Process | cwd | Started |
| --- | --- | --- | --- | --- |
| 3000 (IPv4) | 59895 | `rsbuild-node` (rsbuild dev, PPID 59856 `npm run start`) | `repos/payment-sdk-workspaces/packages/pay-by-link` | Wed 16 Sep 03:51:54 2026 |
| 3000 (IPv6 `[::1]`) | 60159 | `node .../vite` (PPID 60136 `npm start`) | `repos/bookingengine-front` | Wed 16 Sep 03:52:08 2026 |

Neither process was killed. `curl http://localhost:3000/` -> `HTTP 200` (Vite dev server answers
plain HTTP). `curl -k https://localhost:3000/` -> connection fails, no TLS handshake (`000`).
`playwright.config.ts` sets `PBL_PORT = 3000` and `reuseExistingServer: !isCI`, so Playwright saw a
listener and skipped starting its own `npx rsbuild preview` (which serves HTTPS via
`pluginBasicSsl`). The pay-by-link project's `baseURL` is `https://localhost:3000`, so every request
to that origin fails at the TLS layer.

No separate listeners were found on 3105 or 3106 outside of a test run (the mock API on 3105 starts
per-run via `webServer` and was not running at the time of this check).

## Flake measurements

- `boot-settings.spec.ts:424` alone, `--repeat-each=3`: **3/3 pass**, 1.9-2.0s each. Log:
  `tmp/handoffs/paym-17589-boot-settings-repeat3.log`.
- Whole `payment-sdk` project under load, `--repeat-each=2` (144 tests): **143 passed, 1 failed**.
  The one failure is `boot-settings.spec.ts:424` again (16.8s before timing out, vs ~1.6s normally).
  No other Stripe Payment Element test in the same describe block failed in this run. Log:
  `tmp/handoffs/paym-17589-payment-sdk-repeat2.log`.

This confirms the thread dump: the test is not broken, it flakes under full-suite parallel load
(`fullyParallel: true`, `workers: undefined` locally = one worker per CPU core). CI runs
`workers: 1` with 2 retries, which hides the flake. The describe block ("Stripe Payment Element
gating") loads Stripe's real script and mounts a real Payment Element (not a shim), so its 15s
`toBeVisible` timeout competes with every other worker's CPU and network activity.

## Files read for the fix

- `packages/e2e-tests/playwright.config.ts` - `PBL_PORT = 3000` (`playwright.config.ts:12`),
  `pay-by-link` project `baseURL` at line 54, `webServer` entry at lines 87-97 with
  `reuseExistingServer: !isCI`.
- `packages/e2e-tests/src/globalSetup.ts` - existing fail-fast pattern: probes
  `http://127.0.0.1:<MOCK_API_PORT>/__e2e/info`, compares the reported checkout root, throws with a
  clear message and an env-var escape hatch (`E2E_MOCK_PORT`) if it doesn't match. No equivalent
  exists for the PBL port.
- `packages/e2e-tests/src/pages/PayByLinkApp.ts` - `goto()` (line 147) and `gotoSubRoute()`
  (line 154) hardcode `https://localhost:3000`.
- Hardcoded `https://localhost:3000` also appears in: `tests/pay-by-link/a11y.spec.ts` (2),
  `tests/pay-by-link/declined-pending-expired.spec.ts` (`const BASE`, used 11 times),
  `tests/pay-by-link/errors.spec.ts` (7), `tests/pay-by-link/conv-fee-voucher.spec.ts` (2),
  `tests/pay-by-link/status-gates.spec.ts` (5). 19 real usages plus one comment mention in
  `smoke.spec.ts`.
- `packages/pay-by-link/rsbuild.config.ts` - `server.port` reads `DEV_PORT` from `.env` (default
  3000 if unset); `pluginBasicSsl()` is what makes the preview HTTPS.
  `npx rsbuild preview --help` confirms a `--port <port>` flag exists and is documented as setting
  "the port number for the server" - it overrides `server.port` from config.
- `packages/e2e-tests/README.md` "## Ports" - 3000 is documented as "PBL rsbuild preview, HTTPS,
  self-signed, tier 1 only"; 3001 and 3003 are marked "(reserved)"; 3105 is the E2E mock API.
- `packages/e2e-tests/.env.example` - no PBL port variable exists yet.
- `tests/payment-sdk/boot-settings.spec.ts:296-449` - the "Stripe Payment Element gating" describe.
  All 7 tests in it use `PaymentSdkHarness` with `preset: 'beng'` and a real `stripe-element`
  mock-API scenario; only the last two tests (`amount 0` at 383, and PAYM-16506 at 424) assert on
  the mounted iframe/element with a 15s timeout.
- `harness/payment-sdk/beng-harness.tsx` - the harness's `onReady` callback
  (`onReadyCalledRef`, lines 225-347) reports SDK-level readiness, not a Stripe-Payment-Element-
  specific load signal. `StripePaymentForm.tsx`
  (`packages/payment-sdk/src/components/ui-elements/StripePaymentElement/StripePaymentForm.tsx`)
  renders `@stripe/react-stripe-js`'s `PaymentElement` with only an `onChange` handler - no
  `onReady`/`onLoadError` prop is wired up, so Stripe's own `loaderror` event has no application
  listener and only reaches the console, which is what `consoleGuard` in `src/fixtures.ts:184`
  catches and fails the test on.

## Fix plan

### A. Dedicated PBL preview port

- `packages/e2e-tests/playwright.config.ts`: change `const PBL_PORT = 3000` to
  `const PBL_PORT = Number(process.env.E2E_PBL_PORT) || 3106` (mirrors the existing
  `E2E_MOCK_PORT` pattern in `globalSetup.ts`). 3106 sits next to the mock API's 3105 and does not
  collide with the README's reserved 3001/3003 or the web component's 3005.
- Change the `webServer` command for the PBL entry from `npx rsbuild preview` to
  `` `npx rsbuild preview --port ${PBL_PORT}` `` (confirmed flag, overrides `server.port`).
- Add one helper - `pblUrl(path: string): string` in a new `src/pblBase.ts` (parallel to the
  existing `src/urlHosts.ts`) - that reads the port the same way `playwright.config.ts` does and
  returns `` `https://localhost:${PBL_PORT}${path}` ``. Replace all 19 hardcoded
  `https://localhost:3000` call sites (`PayByLinkApp.ts` x2, `declined-pending-expired.spec.ts`'s
  `BASE` const, `a11y.spec.ts`, `errors.spec.ts`, `conv-fee-voucher.spec.ts`,
  `status-gates.spec.ts`) with calls to this helper. Keep the `pay-by-link` project's `baseURL` in
  `playwright.config.ts` in step with the same `PBL_PORT` value.
- Update `packages/e2e-tests/README.md` "## Ports" table to add 3106 ("PBL rsbuild preview for
  E2E, HTTPS, self-signed") and note that 3000 is no longer used by the E2E suite (BEng/Vite and
  local `./psw start` keep 3000 for manual dev work). Add `E2E_PBL_PORT` to `.env.example` with a
  comment matching the style of the existing `E2E_MOCK_PORT` var.

### B. Fail fast on a foreign PBL server

Add a probe to `src/globalSetup.ts`, alongside the existing mock-API check, scoped to the new
`E2E_PBL_PORT`:

- `GET https://127.0.0.1:<PBL_PORT>/` with certificate verification off (Node's `https.get` with
  `rejectUnauthorized: false`), short timeout (2s, matching the mock-API probe).
- No answer -> return normally; Playwright will start its own `rsbuild preview`.
- An answer without a marker only this build has -> throw, naming the port, what answered (status
  code / whether it was plain HTTP), and `E2E_PBL_PORT` as the override. Use the page `<title>` -
  the built `index.html` has `<title>Pay by Link</title>` (verified in
  `packages/pay-by-link/build/index.html`) - no other local dev server on this workspace uses that
  title. Checking for TLS success plus the title string catches both failure modes from this
  session: a plain-HTTP Vite server and a differently-titled app.
- Message wording should mirror the existing mock-API throw in `globalSetup.ts:50-58` for
  consistency.

### C. The Stripe Payment Element flake

Measured: isolated the test passes 3/3; under full-suite parallel load it failed 1/144, always the
same test (`boot-settings.spec.ts:424`), and no sibling Stripe Payment Element test in the same
describe failed alongside it. That points at resource contention (CPU/network) during the real
Stripe script load, not app or test logic.

Recommended: wrap the "Stripe Payment Element gating" describe (`boot-settings.spec.ts:296`) in
`test.describe.configure({ mode: 'serial' })`. This is the smallest change that directly targets
the contention - it stops this describe's 7 tests from running concurrently with each other and
with the rest of the parallel suite's workers competing for the same machine, without touching
global `workers`/`retries` config that would slow down every other spec. It needs no source changes
in `payment-sdk` and does not touch `StripePaymentForm.tsx`.

Not recommended for this fix:
- Allowlisting `loaderror` in `consoleErrorAllowlist` - would hide a real regression if the SDK
  ever fails to load Stripe's Payment Element in production, not just under local test load.
- Waiting on a Payment-Element-specific ready signal - `StripePaymentForm.tsx` does not currently
  wire up Stripe's `onLoadError`/ready callback, so this would require an SDK source change
  (`packages/payment-sdk`) to add a prop that does not exist today, which is a larger and riskier
  change than the test-only serial-mode fix for a load-order flake.
- A single retry of the flag flip - masks the flake rather than removing the contention that causes
  it, and local runs currently use `retries: 0` on purpose (thread dump section 4b notes CI's
  retry+`workers:1` combination is exactly what hides this).

## Status - 2026-09-16 - step 1: local e2e failure investigation

Done: confirmed branch/clean/up-to-date; ran the suite once (128 passed, 54 failed, 2 skipped,
matches thread dump within the known flake); measured the flake (3/3 isolated pass, 1/144 fail
under load, same test each time, no other Stripe Payment Element test affected); read every file
listed in the task and recorded exact line numbers; wrote the fix plan above (A/B/C) with the
smallest-change option chosen and justified for C.

No files were edited or committed. No processes were killed - PIDs 59895 and 60159 are still
running on port 3000, untouched.

Next step (not done here): implement plan A/B/C - add `E2E_PBL_PORT` support in
`playwright.config.ts`, the `src/pblBase.ts` helper, replace the 19 hardcoded URLs, add the PBL
probe to `globalSetup.ts`, add `test.describe.configure({ mode: 'serial' })` to the Stripe Payment
Element gating describe, update `README.md` and `.env.example`, then re-run `npm run test:e2e` and
the two repeat-each measurements above to confirm both fixes hold.

## Status - 2026-09-16 - step 2: implement A/B/C

Branch `fix/PAYM-17589-e2e-pbl-port-and-spe-flake` off `feat/PAYM-17589-e2e-tests` at `714aa02f`
(clean, matched origin). Pushed as 3 commits: `6f26ff19` (A: dedicated port 3106 + `pblUrl()`
helper, replaces all 20 `localhost:3000` occurrences, README/`.env.example`), `15640d69` (B:
fail-fast probe in `globalSetup.ts`), `60de51ab` (C: serial mode + timeout/slow fixes for the
Stripe Payment Element gating flake).

**Deviation from the plan doc's C recommendation, with evidence.** Serial mode alone
(`test.describe.configure({ mode: 'serial' })`) was implemented exactly as specified, but measured
insufficient against this step's own gate (`--repeat-each=2` on the `payment-sdk` project must have
zero Payment Element failures): first post-serial-mode run still failed once in 144, on a
*different* test in the same describe (`boot-settings.spec.ts:339`, not the previously-flaky :424),
with 4 tests in the file not run because a serial-mode failure stops the rest of that file. This
shows serial mode reduces contention between the describe's own 7 tests, but does not remove
contention from the rest of the parallel suite's other workers, which still run concurrently and
still cause the same real-Stripe-load timeout risk. Root cause is unchanged from the thread dump:
Stripe's real Payment Element script occasionally takes longer to load under full-suite CPU/network
contention than the assertion's timeout allows.

Added two small, non-masking changes on top of serial mode, applied only to the 3 tests in that
describe that mount the real Stripe Payment Element: raised the 3 `toBeVisible` timeouts from 15s to
30s (matching the 30s convention already used for other real-render waits in this suite, e.g.
`tests/pay-by-link/*.spec.ts`), and added `test.slow()` (Playwright's built-in 3x-timeout marker) to
those same 3 tests, after discovering the first attempt (30s assertion timeout with the default 30s
test-level timeout) made the *whole test* time out before the assertion's own timeout could report a
specific reason. Neither change masks a real regression - both still fail if the element genuinely
never mounts, they just give a real, load-sensitive network+render operation more wall-clock room
before failing, which is what the plan doc's own measurements (isolated: 3/3 pass in ~2s; under
load: consistently 1/144, always a real-mount timeout, never app logic) point to as the correct
fix once serial mode alone is shown insufficient.

**Gates (all from `packages/e2e-tests` unless noted, sandbox disabled):**

- `npm run lint`: PASS (no changes needed), run twice (after A/B/C, and once more after the C
  timeout/slow additions).
- `npm run test:e2e` from the repo root, twice, after the full A/B/C implementation: both fully
  green - **182 passed, 2 skipped, 0 failed** each time (40-46s). Logs:
  `tmp/handoffs/paym-17589-e2e-step2-run1-final.log`, `...-run2-final.log`. (Two earlier runs
  immediately after implementing A/B, before the C timeout fix, were also 182/2/0 - the SPE flake
  hadn't reproduced yet at that lower sample size: `...-run1.log`, `...-run2.log`.)
- `npx playwright test --project=payment-sdk --repeat-each=2 --reporter=list`: FAILED once with
  serial-mode-only C (1/144, see deviation above; logs `...-repeat2.log`), FAILED once more with the
  30s-timeout-only attempt (test-level timeout collision; logs `...-repeat2-v2.log`,
  `...-repeat2-v3.log`), then PASSED twice in a row after adding `test.slow()` - **144/144** both
  times (`...-repeat2-v4.log`, `...-repeat2-v5.log`).
- PBL port probe: started a throwaway `python3 -m http.server 3106` (stopped after, since I started
  it), ran `npx playwright test --project=pay-by-link --reporter=list` - failed immediately in
  `globalSetup`, before any test ran and before the PBL preview build was even attempted, with the
  message naming port 3106, the TLS/connection error, and the `E2E_PBL_PORT` override
  (`...-probe-test.log`). Stopped the throwaway server; re-ran the same command and got **54/54
  passed** (`...-probe-recovery.log`).
- `E2E_PBL_PORT=3107 npm run test:e2e`: **182 passed, 2 skipped, 0 failed**
  (`...-override-port.log`). Verified the override is load-bearing, not coincidental: re-ran with a
  throwaway plain HTTP server actively occupying the *default* port 3106 and `E2E_PBL_PORT=3107` -
  still **54/54 passed** against the `pay-by-link` project, proving the override bypasses the
  occupied default port (`...-override-verify.log`, `...-override-verify-server.log`).
- Port 3000 (PIDs 59895, 60159, from the earlier investigation) verified still listening and
  untouched before and after every run in this step.

All logs are under `tmp/handoffs/` in ai-workspace with the `paym-17589-e2e-step2-` prefix.

**What the next step needs:** the branch `fix/PAYM-17589-e2e-pbl-port-and-spe-flake` is pushed
(3 commits on top of `714aa02f`) but not merged and no PR was opened (out of scope for this step).
The working checkout was left back on `feat/PAYM-17589-e2e-tests` at `714aa02f`, clean, as found.

## Status - 2026-09-16 - step 3: open PR, watch checks

Done: verified `origin/fix/PAYM-17589-e2e-pbl-port-and-spe-flake` still contains all 3 step-2
commits on top of `714aa02f`. Opened
[PR #498](https://github.com/cloudbeds/payment-sdk-workspaces/pull/498) with `/create-pr` against
base `feat/PAYM-17589-e2e-tests` (not `main`) so the fix lands inside PR #492, using the checkout
-then-restore pattern (checked out the fix branch, ran the skill, checked `feat/PAYM-17589-e2e-tests`
back out afterward - working tree confirmed clean and back on that branch, no other changes
disturbed).

Watched checks with `gh pr checks 498 --watch`. Only two checks trigger against this base branch
(`AI PR Review / Generate description`, `flag-existence / Verify flags exist in LaunchDarkly`) and
both passed. The `E2E tests` job in
`.github/workflows/on-push-or-pull-request-to-main.yml:5-8` only fires on `pull_request: branches:
[main]`, so it does not run on a PR targeting `feat/PAYM-17589-e2e-tests` - confirmed by reading the
workflow trigger, not assumed. No CI failures to fix; no fix rounds were needed. The E2E job will
run for real once PR #492 (which will include this branch) targets `main`.

Not merged. No Jira transition, no LaunchDarkly writes, no Slack posts. Wrote
`tmp/handoffs/paym-17589-e2e-fix-summary-2026-09-16.md` (first line: "Not posted; Andrew posts.")
with the PR link, before/after totals, port/variable, flake fix rationale, and a note that PR #492's
description could mention the new port.

**What the next step needs:** PR #498 is open against `feat/PAYM-17589-e2e-tests`, checks green (the
two that apply), not merged. Andrew reviews and merges when ready; the real end-to-end gate is
whatever runs when PR #492 lands on `main`.
