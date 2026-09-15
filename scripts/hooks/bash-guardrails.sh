#!/usr/bin/env bash
# PreToolUse guard for Bash commands. Deterministic enforcement of guardrails
# that previously lived as prose in CLAUDE.md / .claude/rules:
#   1. Bulk-destructive git commands (git reset --hard, git checkout
#      origin/<branch> -- .) are blocked — they silently discard work.
#   2. git commit with an inline -m message must carry a Co-Authored-By
#      trailer (was .claude/rules/co-authored-by.md).
#   3. gh, npm install/ci, and git config writes fail on the sandbox
#      proxy/deny list — blocked unless the call disables the sandbox.
#   4. Direct graft invocations (bare graft, npx graft, graft-dev, the graft
#      cli.js) are blocked — repos/ is a git-ignored federation-mode graft
#      workspace and only ./cb graft sets GRAFT_CONTEXT_MAP correctly.
#
# Exit 2 blocks the tool call and feeds stderr back to Claude as guidance.
set -uo pipefail

payload=$(cat)
cmd=$(printf '%s' "$payload" | jq -r '.tool_input.command // ""')
[ -z "$cmd" ] && exit 0

# Anchor git patterns to command position (start of string or after ; & | ()
# so text inside quoted strings — e.g. commit messages mentioning these
# commands — doesn't false-positive.
GIT_AT_CMD='(^|[;&|(])[[:space:]]*git[[:space:]]+(-C[[:space:]]+[^[:space:]]+[[:space:]]+)?'

# 1. Bulk-destructive git commands
if printf '%s' "$cmd" | grep -qE "${GIT_AT_CMD}reset[[:space:]]+(--hard|--merge)"; then
  echo "Blocked by guardrail: 'git reset --hard/--merge' silently discards work. Use targeted restores (git restore <file>, git checkout <ref> -- <file>) instead. If the user explicitly asked for a hard reset, tell them it is hook-blocked and they can run it themselves." >&2
  exit 2
fi
if printf '%s' "$cmd" | grep -qE "${GIT_AT_CMD}checkout[[:space:]]+origin/[^[:space:]]+[[:space:]]+--[[:space:]]+\."; then
  echo "Blocked by guardrail: 'git checkout origin/<branch> -- .' bulk-reverts files silently. Check out the specific files you need instead." >&2
  exit 2
fi

# 2. Co-Authored-By trailer on commits with an inline message. Skips
# amend/reuse forms, which legitimately carry no new message text.
if printf '%s' "$cmd" | grep -qE "${GIT_AT_CMD}commit" \
  && printf '%s' "$cmd" | grep -qE '(^|[[:space:]])(-m|--message)([[:space:]=]|$)' \
  && ! printf '%s' "$cmd" | grep -qE -- '--amend|--no-edit|--reuse-message|--fixup|--squash' \
  && ! printf '%s' "$cmd" | grep -q 'Co-Authored-By:'; then
  echo "Blocked by guardrail: commit message is missing the Co-Authored-By trailer. Re-run with a second -m flag: -m \"Co-Authored-By: Claude <noreply@anthropic.com>\"" >&2
  exit 2
fi

# 3. Sandbox-incompatible commands: allow when the call already disables the
# sandbox, otherwise block with instructions to retry unsandboxed.
unsandboxed=$(printf '%s' "$payload" | jq -r '.tool_input.dangerouslyDisableSandbox // false')
if [ "$unsandboxed" != "true" ]; then
  blocked=""
  if printf '%s' "$cmd" | grep -qE '(^|[;&|(])[[:space:]]*gh[[:space:]]'; then
    blocked="gh"
  elif printf '%s' "$cmd" | grep -qE '(^|[;&|(])[[:space:]]*npm[[:space:]]+(install|ci|i)([[:space:]]|$)'; then
    blocked="npm install"
  elif printf '%s' "$cmd" | grep -qE "${GIT_AT_CMD}config" \
    && ! printf '%s' "$cmd" | grep -qE "${GIT_AT_CMD}config[[:space:]]+(--get|--list|-l)"; then
    blocked="git config write"
  fi
  if [ -n "$blocked" ]; then
    echo "Blocked by guardrail: '$blocked' fails inside the sandbox (proxy/deny list). Retry the exact same command with dangerouslyDisableSandbox: true." >&2
    exit 2
  fi
fi

# 4. Direct graft invocations. `repos/` is a git-ignored, federation-mode
# graft workspace: only `./cb graft <args>` (and the index script it wraps)
# know to set GRAFT_CONTEXT_MAP so child graphs land in graft/children/
# instead of inside a child repo. A bare/npx graft call would run graft's own
# discovery at `repos/` and write graphs into the nested clones.
graft_blocked=0
if printf '%s' "$cmd" | grep -qE 'npx[[:space:]]+graft([[:space:]]|$)'; then
  graft_blocked=1
elif printf '%s' "$cmd" | grep -qE '(^|[;&|(])[[:space:]]*graft([[:space:]]|$)'; then
  graft_blocked=1
elif printf '%s' "$cmd" | grep -q 'graft-dev'; then
  graft_blocked=1
elif printf '%s' "$cmd" | grep -q '@nanonets/graft/dist/cli.js'; then
  graft_blocked=1
fi
if [ "$graft_blocked" -eq 1 ]; then
  trimmed=$(printf '%s' "$cmd" | sed -E 's/^[[:space:]]+//')
  if printf '%s' "$trimmed" | grep -qE '^\./cb[[:space:]]+graft([[:space:]]|$)' \
    || printf '%s' "$cmd" | grep -q 'scripts/graft-index.sh' \
    || printf '%s' "$cmd" | grep -q 'scripts/graft/mcp-smoke.mjs'; then
    graft_blocked=0
  fi
fi
if [ "$graft_blocked" -eq 1 ]; then
  echo "Blocked by guardrail: run graft through ./cb graft <args> (it sets GRAFT_CONTEXT_MAP so graphs never land inside repos/)" >&2
  exit 2
fi

exit 0
