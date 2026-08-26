#!/usr/bin/env bash
# PostToolUse hook: auto-format after editing TypeScript files.
# Finds the nearest repo root, runs the repo's formatter (biome or eslint or
# prettier) on the edited file. Does NOT run full tsc — that is deferred to
# pre-commit and explicit `npm run lint:ts` runs so each edit stays fast.

set -euo pipefail

# Hooks receive a JSON payload on stdin; the edited file path lives at
# .tool_input.file_path (Edit/Write) or .tool_response.filePath.
INPUT="$(cat 2>/dev/null || true)"
FILE_PATH="$(jq -r '.tool_input.file_path // .tool_response.filePath // empty' <<<"$INPUT" 2>/dev/null || true)"
[[ -z "$FILE_PATH" ]] && FILE_PATH="${CLAUDE_FILE_PATH:-}"

# Exit early if no file path or not a formattable file
[[ -z "$FILE_PATH" ]] && exit 0
case "$FILE_PATH" in
    *.ts|*.tsx|*.js|*.jsx|*.json|*.jsonc|*.css) ;;
    *) exit 0 ;;
esac

# Skip declaration files
[[ "$FILE_PATH" == *.d.ts ]] && exit 0

# Find the nearest directory with a package.json (the repo root)
DIR="$(dirname "$FILE_PATH")"
REPO_ROOT=""
while [[ "$DIR" != "/" ]]; do
    if [[ -f "$DIR/package.json" ]]; then
        REPO_ROOT="$DIR"
        break
    fi
    DIR="$(dirname "$DIR")"
done

[[ -z "$REPO_ROOT" ]] && exit 0

cd "$REPO_ROOT"

# Auto-format the edited file using whatever formatter the repo has.
# Detection order: biome binary > prettier config > eslint config.
BIOME_BIN="$REPO_ROOT/node_modules/@biomejs/biome/bin/biome"
if [[ -x "$BIOME_BIN" ]]; then
    "$BIOME_BIN" check --write "$FILE_PATH" 2>&1 | tail -5 || true
elif [[ -f "$REPO_ROOT/.prettierrc" || -f "$REPO_ROOT/.prettierrc.js" || -f "$REPO_ROOT/.prettierrc.json" || -f "$REPO_ROOT/prettier.config.js" || -f "$REPO_ROOT/prettier.config.mjs" ]]; then
    npx --no-install prettier --write "$FILE_PATH" 2>&1 | tail -5 || true
elif [[ -f "$REPO_ROOT/.eslintrc" || -f "$REPO_ROOT/.eslintrc.js" || -f "$REPO_ROOT/.eslintrc.json" || -f "$REPO_ROOT/eslint.config.js" || -f "$REPO_ROOT/eslint.config.mjs" ]]; then
    npx --no-install eslint --fix "$FILE_PATH" 2>&1 | tail -5 || true
fi
