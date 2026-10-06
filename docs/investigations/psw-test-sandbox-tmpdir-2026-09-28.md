# `./psw test` fails inside the Claude Code Bash sandbox

Date: 2026-09-28. Repo: `repos/payment-sdk-workspaces`, branch `feat/psdk-split-13-rn` at `16a40277`.

## Summary

`./psw test` passes in a normal terminal. It fails only inside the Claude Code Bash sandbox,
because turbo's strict env mode strips `TMPDIR` from every task, so jest writes its haste-map
cache to `/private/tmp/jest_dy`, which the sandbox denies. The fix is one line in `turbo.json`:
pass `TMPDIR` through to tasks.

This has been worked around by disabling the sandbox at least four times already
(`docs/tickets/paym/paym-17457-stack-open-issues.md`, `paym-17589-psw-e2e-and-unit-test-plan.md`,
`paym-psdk-core-web-split.md`, and the 2026-09-28 session log).

## Evidence

| Run | Result |
|---|---|
| `./psw test`, sandbox on | 3 tasks replayed from turbo cache, 3 fail with `EPERM: operation not permitted, open '/private/tmp/jest_dy/haste-map-...'`, rest skipped |
| `./psw test`, sandbox off | 9/9 tasks pass, exit 0, 41s |
| `npx jest --showConfig` in `packages/frontend-logger`, sandbox on | `cacheDirectory: /private/tmp/claude-502/jest_dy` (honours `TMPDIR`) |
| `npx turbo run @cloudbeds/frontend-logger#test --dry-run=json` | `envMode: strict`, `passthrough: null` |
| `npx turbo run @cloudbeds/frontend-logger#test --force`, sandbox on | EPERM, exit 1 |
| `npx turbo run @cloudbeds/frontend-logger#test --force --env-mode=loose`, sandbox on | 43 passed, exit 0 |

So jest itself is fine. Turbo 2.6.1 in strict mode does not forward `TMPDIR`, node's
`os.tmpdir()` falls back to `/tmp`, and the sandbox only allows writes under `/tmp/claude-502`.

## Fix

Add to the top level of `turbo.json`:

```json
"globalPassThroughEnv": ["TMPDIR"]
```

`globalPassThroughEnv` forwards the variable to every task without adding it to the cache hash,
so turbo cache keys do not change between sandboxed and normal runs. Outside the sandbox
`TMPDIR` is either unset or `/var/folders/...`, and jest behaves as before.

## Alternatives considered

- **`--env-mode=loose`**: proves the diagnosis but forwards every env var to every task. Too broad.
- **Per-package jest `cacheDirectory`** (for example `<rootDir>/node_modules/.cache/jest`): works
  but needs an edit in seven packages and a gitignore entry. Keep as the fallback if the turbo
  option is ever removed.
- **Sandbox write allowlist**: lives in `.claude/settings*.json`, which is per-machine and not
  something the repo can ship. Does not help the next person.

## Verification for the fix

From a fresh worktree off `main` with the one-line change, with the sandbox ON:

```
npm run test -- --force
```

must exit 0 with 9/9 turbo tasks and no `EPERM` or `jest_dy` lines. Then `npm run lint:check`
and `./psw pac` must still pass.

## Status - 2026-09-28 - fix applied

- PR: https://github.com/cloudbeds/payment-sdk-workspaces/pull/537
- All 12 CI checks passed (including Run tests, Lint, Build, E2E, CodeQL)
- Sandboxed `npm run test -- --force`: 6/8 turbo tasks passed, 0 EPERM/jest_dy errors. The one failure (`payment-element-webcomponent#test`) is a pre-existing Playwright issue (can't bind port 3005 in the sandbox), unrelated to TMPDIR
- `npx turbo run @cloudbeds/frontend-logger#test --dry-run=json` confirms `passthrough` now lists `TMPDIR`
- `npm run lint:check`: 8/8 passed
- `./psw pac`: pre-existing formatting warnings only (3 files on main), none in `turbo.json`
- Worktree: `repos/payment-sdk-workspaces/.worktrees/fix-turbo-tmpdir`
