# Prompt: Fix dead Node matrix in PSW CI workflow

In `cloudbeds/payment-sdk-workspaces`, the file `.github/workflows/on-push-or-pull-request-to-main.yml` has a `tests` job with a matrix strategy that's dead code. Read `docs/tickets/paym/paym-17518-ci-matrix-cleanup.md` for the full analysis.

## Task

1. Create a branch `fix/remove-dead-node-matrix` from `main` in `repos/payment-sdk-workspaces`
2. Edit `.github/workflows/on-push-or-pull-request-to-main.yml`:
   - Remove the `strategy` and `matrix` block from the `tests` job
   - Remove `fail-fast: false`
   - Change the step name from `Setting up Node.js (v${{ matrix.node-version }}.x)` to `Setting up Node.js`
   - Keep everything else unchanged
3. Commit: `fix: remove dead Node version matrix from CI test job`
4. Push and open a PR using `/create-pr`

The change is mechanical - no test logic changes, just removing the matrix wrapper that causes the same tests to run twice.
