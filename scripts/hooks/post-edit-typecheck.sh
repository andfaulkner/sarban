#!/usr/bin/env bash
# PostToolUse hook: auto-format and typecheck after editing TypeScript files.
# Finds the nearest repo, runs biome --write on the edited file (if available),
# then runs typecheck. Designed to be fast — exits early for non-TS files.

set -euo pipefail

FILE_PATH="${CLAUDE_FILE_PATH:-}"

# Exit early if no file path or not a TypeScript file
[[ -z "$FILE_PATH" ]] && exit 0
[[ "$FILE_PATH" != *.ts && "$FILE_PATH" != *.tsx ]] && exit 0

# Skip declaration files and config files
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

cd "$REPO_ROOT"

# Auto-format the edited file using whatever formatter the repo has
BIOME_BIN="$REPO_ROOT/node_modules/@biomejs/biome/bin/biome"
if [[ -x "$BIOME_BIN" ]]; then
    "$BIOME_BIN" check --write "$FILE_PATH" 2>&1 | tail -5 || true
elif [[ -f "$REPO_ROOT/.prettierrc" || -f "$REPO_ROOT/.prettierrc.js" || -f "$REPO_ROOT/.prettierrc.json" || -f "$REPO_ROOT/prettier.config.js" ]]; then
    npx --no-install prettier --write "$FILE_PATH" 2>&1 | tail -5 || true
elif [[ -f "$REPO_ROOT/.eslintrc" || -f "$REPO_ROOT/.eslintrc.js" || -f "$REPO_ROOT/.eslintrc.json" || -f "$REPO_ROOT/eslint.config.js" ]]; then
    npx --no-install eslint --fix "$FILE_PATH" 2>&1 | tail -5 || true
fi

# Skip typecheck for test files
[[ "$FILE_PATH" == *.test.ts* ]] && exit 0
[[ "$FILE_PATH" == *.spec.ts* ]] && exit 0

# Check if the repo has a typecheck script in package.json
HAS_TYPECHECK=$(node -e "
  const pkg = require('$REPO_ROOT/package.json');
  console.log(pkg.scripts && pkg.scripts.typecheck ? '1' : '0');
" 2>/dev/null || echo "0")

if [[ "$HAS_TYPECHECK" == "1" ]]; then
    # Run typecheck, cap output, don't fail the hook on type errors
    npm run typecheck --silent 2>&1 | tail -30 || true
else
    # Fallback: run tsc directly if no typecheck script
    npx tsc --noEmit --pretty 2>&1 | tail -30 || true
fi
