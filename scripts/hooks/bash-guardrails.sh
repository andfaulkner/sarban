#!/usr/bin/env bash
# PreToolUse guard for Bash commands. Deterministic enforcement of guardrails
# that previously lived as prose in CLAUDE.md / .claude/rules:
#   1. Bulk-destructive git commands (git reset --hard, git checkout
#      origin/<branch> -- .) are blocked — they silently discard work.
#   2. git commit with an inline -m message must NOT carry a Co-Authored-By
#      (or similar attribution) trailer (.claude/rules/no-co-authored-by.md).
#   3. gh, npm install/ci, and git config writes fail on the sandbox
#      proxy/deny list — blocked unless the call disables the sandbox.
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

# 2. No attribution trailers (Co-Authored-By, Generated-by, Written-by,
# Created-with) on commits with an inline message.
if printf '%s' "$cmd" | grep -qE "${GIT_AT_CMD}commit" \
  && printf '%s' "$cmd" | grep -qE '(^|[[:space:]])(-m|--message)([[:space:]=]|$)' \
  && printf '%s' "$cmd" | grep -qiE 'co-authored-by:|generated[- ]by:|written[- ]by:|created[- ]with:'; then
  echo "Blocked by guardrail: commit message contains an attribution trailer (Co-Authored-By/Generated-by/etc). Remove it — .claude/rules/no-co-authored-by.md forbids these." >&2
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

exit 0
