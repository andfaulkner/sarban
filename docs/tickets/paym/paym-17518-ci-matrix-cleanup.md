# CI Workflow Cleanup: Remove Dead Node Matrix

**Repo:** `cloudbeds/payment-sdk-workspaces`
**File:** `.github/workflows/on-push-or-pull-request-to-main.yml`
**Discovered during:** PAYM-17518 implementation (PR #486)

## Problem

The `tests` job uses a matrix strategy with two Node versions:

```yaml
tests:
  name: Run tests
  runs-on: x8-core
  strategy:
    matrix:
      node-version: ['lts/*', 'current']
    fail-fast: false
  steps:
    - uses: actions/checkout@v4
    - name: Setting up Node.js (v${{ matrix.node-version }}.x)
      uses: actions/setup-node@v6
      with:
        node-version-file: '.nvmrc'    # <-- reads .nvmrc, ignores matrix value
```

The `setup-node` step uses `node-version-file: '.nvmrc'` instead of `node-version: ${{ matrix.node-version }}`. Both matrix entries run the **exact same Node version** from `.nvmrc`. The matrix value is only interpolated into the step name label - it has zero effect on what actually runs.

## Impact

1. **Every PR runs the full test suite twice** for no reason - doubling CI runner time and cost.
2. **Two identical heavy jobs compete for runner resources** on the `x8-core` pool. The Playwright browser install + Jest across 7 packages + Playwright integration tests is memory-intensive. On 2026-09-02, this caused an OOM kill on the "Run tests (current)" job (11 min runtime, null step conclusion = SIGKILL from OOM killer) while "Run tests (lts/*)" passed with identical tests.

## Fix

Remove the matrix strategy entirely. One test job, one Node version from `.nvmrc`:

```yaml
tests:
  name: Run tests
  runs-on: x8-core
  steps:
    - uses: actions/checkout@v4
    - name: Setting up Node.js
      uses: actions/setup-node@v6
      with:
        node-version-file: '.nvmrc'
    # ... rest unchanged
```

## Evidence

- CI run 33684460648: "Run tests (current)" killed after 11 min, "Run tests (lts/*)" passed
- Both jobs used same Node from `.nvmrc` (verified by reading workflow file)
- `gh api repos/cloudbeds/payment-sdk-workspaces/actions/jobs/100428467856` shows `conclusion: failure`, step `Run npm run test` has `conclusion: null` (process killed, never exited)
