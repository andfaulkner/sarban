#!/usr/bin/env bash
# PreToolUse guard for `git commit` Bash commands.
#
# Blocks the commit (exit 2) when:
#   - a .secrets file is staged in the target repo
#   - the target repo defines an `npm run lint` script and it fails
#     (skipped when the repo has a husky pre-commit hook, which already lints)
#
# Reads the Claude Code hook payload on stdin. Resolves the repo the commit
# targets by honoring a leading `cd <dir> &&` or a `git -C <dir>` flag;
# otherwise uses the hook's working directory (the workspace root).
set -uo pipefail

payload=$(cat)
cmd=$(printf '%s' "$payload" | jq -r '.tool_input.command // ""')

case "$cmd" in
  *"git commit"*) ;;
  *) exit 0 ;;
esac

dir="."
cd_prefix=$(printf '%s' "$cmd" | sed -nE "s/^[[:space:]]*cd[[:space:]]+(\"([^\"]*)\"|'([^']*)'|([^;&|[:space:]]+)).*$/\2\3\4/p")
c_flag=$(printf '%s' "$cmd" | sed -nE "s/.*git[[:space:]]+-C[[:space:]]+(\"([^\"]*)\"|'([^']*)'|([^[:space:]]+)).*/\2\3\4/p")
if [ -n "$c_flag" ]; then
  dir="$c_flag"
elif [ -n "$cd_prefix" ]; then
  dir="$cd_prefix"
fi
cd "$dir" 2>/dev/null || exit 0

staged=$(git diff --cached --name-only 2>/dev/null || true)
if printf '%s\n' "$staged" | grep -qE '(^|/)\.secrets|(^|/)\.env(\.local)?$'; then
  echo "Blocked: a sensitive file (.secrets / .env / .env.local) is staged — unstage it before committing." >&2
  exit 2
fi

# Lint only when the target repo defines a lint script and doesn't already
# lint via husky pre-commit (avoids doubling multi-minute lint runs).
if [ -f package.json ] && [ ! -f .husky/pre-commit ] \
  && jq -e '.scripts.lint' package.json >/dev/null 2>&1; then
  if ! npm run lint --silent; then
    echo "Blocked: npm run lint failed — fix lint errors before committing." >&2
    exit 2
  fi
fi

exit 0
