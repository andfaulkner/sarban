#!/usr/bin/env bash
# PostToolUse hook: run typecheck after editing TypeScript files.
# Finds the nearest repo with a typecheck script and runs it.
# Designed to be fast — exits early for non-TS files, uses --noEmit,
# and caps output to avoid flooding the conversation.

set -euo pipefail

FILE_PATH="${CLAUDE_FILE_PATH:-}"

# Exit early if no file path or not a TypeScript file
[[ -z "$FILE_PATH" ]] && exit 0
[[ "$FILE_PATH" != *.ts && "$FILE_PATH" != *.tsx ]] && exit 0

# Skip test files, declaration files, and config files
[[ "$FILE_PATH" == *.test.ts* ]] && exit 0
[[ "$FILE_PATH" == *.spec.ts* ]] && exit 0
[[ "$FILE_PATH" == *.d.ts ]] && exit 0
[[ "$FILE_PATH" == *tsconfig*.json ]] && exit 0

# Find the nearest directory with a package.json (the repo root)
DIR="$(dirname "$FILE_PATH")"
REPO_ROOT=""
while [[ "$DIR" != "/" ]]; do
    if [[ -f "$DIR/package.json" && -f "$DIR/tsconfig.json" ]]; then
        REPO_ROOT="$DIR"
        break
    fi
    DIR="$(dirname "$DIR")"
done

[[ -z "$REPO_ROOT" ]] && exit 0

# Check if the repo has a typecheck script in package.json
HAS_TYPECHECK=$(node -e "
  const pkg = require('$REPO_ROOT/package.json');
  console.log(pkg.scripts && pkg.scripts.typecheck ? '1' : '0');
" 2>/dev/null || echo "0")

if [[ "$HAS_TYPECHECK" == "1" ]]; then
    cd "$REPO_ROOT"
    # Run typecheck, cap output, don't fail the hook on type errors
    npm run typecheck --silent 2>&1 | tail -30 || true
else
    # Fallback: run tsc directly if no typecheck script
    cd "$REPO_ROOT"
    npx tsc --noEmit --pretty 2>&1 | tail -30 || true
fi
