#!/usr/bin/env bash
# Run local validation (lint, typecheck, test) across multiple repos.
# Usage: validate-repos.sh <repo1> [repo2] [repo3] ...
# Runs each repo's validation commands from package.json scripts.
# Outputs pass/fail per repo and exits non-zero if any fail.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"

source "$SCRIPT_DIR/../_load-repo-paths.sh" "$PROJECT_DIR"

if [[ $# -eq 0 ]]; then
    echo "Usage: validate-repos.sh <repo1> [repo2] ..." >&2
    exit 1
fi

results=()
failures=0

for repo in "$@"; do
    repo_dir="${DIR_PATH[$repo]:-$PROJECT_DIR/repos/$repo}"
    if [[ ! -d "$repo_dir" ]]; then
        echo "SKIP $repo — not found" >&2
        continue
    fi

    cd "$repo_dir"
    echo "=== Validating $repo ==="

    repo_ok=true

    # Detect available scripts from package.json
    has_script() {
        node -e "const p=require('./package.json'); process.exit(p.scripts && p.scripts['$1'] ? 0 : 1)" 2>/dev/null
    }

    # Run typecheck
    if has_script typecheck; then
        if npm run typecheck --silent 2>&1 | tail -20; then
            echo "  typecheck: PASS"
        else
            echo "  typecheck: FAIL"
            repo_ok=false
        fi
    fi

    # Run lint
    if has_script lint; then
        if npm run lint --silent 2>&1 | tail -20; then
            echo "  lint: PASS"
        else
            echo "  lint: FAIL"
            repo_ok=false
        fi
    fi

    # Run test
    if has_script test; then
        if npm test --silent 2>&1 | tail -20; then
            echo "  test: PASS"
        else
            echo "  test: FAIL"
            repo_ok=false
        fi
    fi

    if $repo_ok; then
        results+=("PASS $repo")
    else
        results+=("FAIL $repo")
        failures=$((failures + 1))
    fi
    echo ""
done

echo "=== Results ==="
for r in "${results[@]}"; do
    echo "  $r"
done

if [[ $failures -gt 0 ]]; then
    echo ""
    echo "$failures repo(s) failed validation."
    exit 1
fi
