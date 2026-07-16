#!/usr/bin/env bash
# PostToolUse hook: auto-format and typecheck after editing TypeScript files.
# Finds the nearest repo, runs biome --write on the edited file (if available),
# then runs typecheck. Designed to be fast — exits early for non-TS files.

set -euo pipefail

# Hooks receive a JSON payload on stdin; the edited file path lives at
# .tool_input.file_path (Edit/Write) or .tool_response.filePath. The old
# CLAUDE_FILE_PATH env var is kept as a fallback for manual invocation.
INPUT="$(cat 2>/dev/null || true)"
FILE_PATH="$(jq -r '.tool_input.file_path // .tool_response.filePath // empty' <<<"$INPUT" 2>/dev/null || true)"
[[ -z "$FILE_PATH" ]] && FILE_PATH="${CLAUDE_FILE_PATH:-}"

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

# Typecheck: run tsc but filter output to only show errors in the edited file.
# tsc requires the full project graph, but we only surface errors the edit introduced.
REL_PATH="${FILE_PATH#"$REPO_ROOT"/}"
npx tsc --noEmit --pretty 2>&1 | grep -A2 "$REL_PATH" | tail -20 || true
