#!/usr/bin/env bash
set -euo pipefail

# fix-pr-checks.sh — Diagnose and auto-fix failing PR CI checks
#
# Usage: fix-pr-checks.sh <pr-url> [--dry-run] [--json] [--verbose]
#
# Assumes CWD is the repo root. The SKILL.md handles navigation.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# --- Defaults ---
DRY_RUN=false
JSON_OUTPUT=false
VERBOSE=false
PR_URL=""

# --- Accumulated state ---
TMPDIR_BASE="${TMPDIR:-/tmp}/fix-pr-checks-$$"
FAILURES_JSON="[]"
ACTIONS_TAKEN=()
NEEDS_ATTENTION=()
FILES_MODIFIED_ALL=()
TOTAL_CHECKS=0
PASSING_CHECKS=0
FAILING_CHECKS=0
PENDING_CHECKS=0

cleanup() {
  rm -rf "$TMPDIR_BASE"
}
trap cleanup EXIT

# ============================================================
# Argument parsing
# ============================================================
parse_args() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --dry-run)  DRY_RUN=true; shift ;;
      --json)     JSON_OUTPUT=true; shift ;;
      --verbose)  VERBOSE=true; shift ;;
      --help|-h)
        echo "Usage: fix-pr-checks.sh <pr-url> [--dry-run] [--json] [--verbose]"
        exit 0
        ;;
      -*)
        echo "Unknown option: $1" >&2
        exit 1
        ;;
      *)
        if [[ -z "$PR_URL" ]]; then
          PR_URL="$1"
        else
          echo "Unexpected argument: $1" >&2
          exit 1
        fi
        shift
        ;;
    esac
  done

  if [[ -z "$PR_URL" ]]; then
    echo "Error: PR URL is required" >&2
    echo "Usage: fix-pr-checks.sh <pr-url> [--dry-run] [--json] [--verbose]" >&2
    exit 1
  fi
}

# ============================================================
# Prerequisites
# ============================================================
validate_prerequisites() {
  if ! command -v gh &>/dev/null; then
    echo "Error: gh CLI is not installed" >&2
    exit 1
  fi
  if ! command -v jq &>/dev/null; then
    echo "Error: jq is not installed" >&2
    exit 1
  fi
  if ! gh auth status &>/dev/null 2>&1; then
    echo "Error: gh CLI is not authenticated. Run 'gh auth login'" >&2
    exit 1
  fi
}

# ============================================================
# PR metadata
# ============================================================
PR_REPO=""
PR_NUMBER=""
PR_BRANCH=""
PR_BASE=""
PR_HEAD_SHA=""

extract_repo_and_number() {
  # Supports: https://github.com/owner/repo/pull/123
  #           owner/repo#123
  if [[ "$PR_URL" =~ github\.com/([^/]+/[^/]+)/pull/([0-9]+) ]]; then
    PR_REPO="${BASH_REMATCH[1]}"
    PR_NUMBER="${BASH_REMATCH[2]}"
  elif [[ "$PR_URL" =~ ^([^/]+/[^#]+)#([0-9]+)$ ]]; then
    PR_REPO="${BASH_REMATCH[1]}"
    PR_NUMBER="${BASH_REMATCH[2]}"
  else
    echo "Error: Cannot parse PR URL: $PR_URL" >&2
    exit 1
  fi
}

fetch_pr_metadata() {
  local pr_json
  pr_json=$(gh pr view "$PR_NUMBER" --repo "$PR_REPO" \
    --json number,headRefName,baseRefName,headRefOid 2>&1) || {
    echo "Error: Failed to fetch PR metadata: $pr_json" >&2
    exit 1
  }
  PR_BRANCH=$(echo "$pr_json" | jq -r '.headRefName')
  PR_BASE=$(echo "$pr_json" | jq -r '.baseRefName')
  PR_HEAD_SHA=$(echo "$pr_json" | jq -r '.headRefOid')
}

# ============================================================
# Check statuses
# ============================================================
fetch_check_statuses() {
  mkdir -p "$TMPDIR_BASE"

  local checks_json
  checks_json=$(gh pr checks "$PR_NUMBER" --repo "$PR_REPO" \
    --json name,state,bucket,link,workflow 2>&1) || {
    echo "Error: Failed to fetch check statuses: $checks_json" >&2
    exit 1
  }

  echo "$checks_json" > "$TMPDIR_BASE/checks.json"

  TOTAL_CHECKS=$(echo "$checks_json" | jq 'length')
  PASSING_CHECKS=$(echo "$checks_json" | jq '[.[] | select(.bucket == "pass")] | length')
  FAILING_CHECKS=$(echo "$checks_json" | jq '[.[] | select(.bucket == "fail")] | length')
  PENDING_CHECKS=$(echo "$checks_json" | jq '[.[] | select(.bucket == "pending")] | length')

  if [[ "$FAILING_CHECKS" -eq 0 ]]; then
    return 0
  fi

  echo "$checks_json" | jq -c '.[] | select(.bucket == "fail")' > "$TMPDIR_BASE/failing_checks.jsonl"
}

# ============================================================
# Log fetching
# ============================================================
extract_run_id() {
  local details_url="$1"
  echo "$details_url" | grep -oE 'runs/[0-9]+' | head -1 | sed 's/runs\///'
}

fetch_failure_logs() {
  local check_name="$1"
  local details_url="$2"
  local run_id
  run_id=$(extract_run_id "$details_url")

  if [[ -z "$run_id" ]]; then
    echo ""
    return
  fi

  local log_file="$TMPDIR_BASE/logs/${run_id}.log"
  if [[ -f "$log_file" ]]; then
    echo "$log_file"
    return
  fi

  mkdir -p "$TMPDIR_BASE/logs"
  if gh run view "$run_id" --repo "$PR_REPO" --log-failed > "$log_file" 2>/dev/null; then
    echo "$log_file"
  else
    echo ""
  fi
}

# ============================================================
# Package manager detection
# ============================================================
detect_package_manager() {
  if [[ -f "pnpm-lock.yaml" ]]; then
    echo "pnpm"
  elif [[ -f "yarn.lock" ]]; then
    echo "yarn"
  else
    echo "npm"
  fi
}

has_npm_script() {
  local script_name="$1"
  [[ -f "package.json" ]] && jq -e ".scripts[\"$script_name\"]" package.json > /dev/null 2>&1
}

is_biome_project() {
  [[ -f "biome.json" ]] || [[ -f "biome.jsonc" ]] || \
    ([[ -f "package.json" ]] && jq -e '.devDependencies["@biomejs/biome"]' package.json > /dev/null 2>&1)
}

# DRY helper: collect git changes, stage them, return 0 if any changes found
collect_and_stage_changes() {
  local changed
  changed=$(git diff --name-only 2>/dev/null || echo "")
  if [[ -n "$changed" ]]; then
    while IFS= read -r f; do
      FILES_MODIFIED_ALL+=("$f")
    done <<< "$changed"
    git add $changed 2>/dev/null
    return 0
  fi
  return 1
}

# ============================================================
# Category detection functions
# Each returns a JSON object via stdout if matched, empty string if not.
# ============================================================

detect_lint() {
  local log_file="$1"
  [[ -z "$log_file" || ! -f "$log_file" ]] && return

  local matched=false
  local details=""

  if grep -qiE '(eslint|Run.*npm run lint|lint failed|potentially fixable with the.*--fix.*option)' "$log_file" 2>/dev/null; then
    matched=true
    local error_count
    error_count=$(grep -cE '^\s+[0-9]+:[0-9]+\s+(error|warning)' "$log_file" 2>/dev/null || echo "0")
    local fixable
    fixable=$(grep -oE '[0-9]+ errors?.*potentially fixable' "$log_file" 2>/dev/null | head -1 || echo "")
    local affected_files
    affected_files=$(grep -oE '/[^ ]+\.(tsx?|jsx?|mjs|cjs)' "$log_file" 2>/dev/null | sort -u | head -10 || echo "")
    details=$(jq -n \
      --arg error_count "$error_count" \
      --arg fixable "$fixable" \
      --arg affected_files "$affected_files" \
      '{error_count: $error_count, fixable_hint: $fixable, affected_files: ($affected_files | split("\n") | map(select(. != "")))}')
  fi

  if [[ "$matched" == "true" ]]; then
    echo "$details"
  fi
}

detect_formatting() {
  local log_file="$1"
  [[ -z "$log_file" || ! -f "$log_file" ]] && return

  local matched=false
  local formatter=""

  if grep -qiE '(prettier.*(error|check failed)|Code style issues found|Run Prettier to fix)' "$log_file" 2>/dev/null; then
    matched=true
    formatter="prettier"
  elif grep -qiE '(biome.*(format|error|check)|biome format)' "$log_file" 2>/dev/null; then
    matched=true
    formatter="biome"
  elif grep -qiE '(dprint.*(check|error))' "$log_file" 2>/dev/null; then
    matched=true
    formatter="dprint"
  elif grep -qiE '(format:check|format:verify|Formatting issues found)' "$log_file" 2>/dev/null; then
    matched=true
    formatter="unknown"
  fi

  if [[ "$matched" == "true" ]]; then
    local affected_files
    affected_files=$(grep -oE '[^ ]+\.(tsx?|jsx?|css|scss|json|md|html)' "$log_file" 2>/dev/null | sort -u | head -10 || echo "")
    jq -n --arg formatter "$formatter" --arg affected_files "$affected_files" \
      '{formatter: $formatter, affected_files: ($affected_files | split("\n") | map(select(. != "")))}'
  fi
}

detect_php_codestyle() {
  local log_file="$1"
  [[ -z "$log_file" || ! -f "$log_file" ]] && return

  if grep -qiE '(php-cs-fixer|phpcs|phpcbf|coding standards.*(error|violation)|Found [0-9]+ errors? affecting)' "$log_file" 2>/dev/null; then
    local error_count
    error_count=$(grep -oE 'Found [0-9]+ errors?' "$log_file" 2>/dev/null | grep -oE '[0-9]+' | head -1 || echo "0")
    local affected_files
    affected_files=$(grep -oE '[^ ]+\.php' "$log_file" 2>/dev/null | sort -u | head -10 || echo "")
    jq -n --arg error_count "$error_count" --arg affected_files "$affected_files" \
      '{error_count: $error_count, affected_files: ($affected_files | split("\n") | map(select(. != "")))}'
  fi
}

detect_typescript() {
  local log_file="$1"
  [[ -z "$log_file" || ! -f "$log_file" ]] && return

  if grep -qE '(error TS[0-9]{4}:|Type .* is not assignable to type|Property .* does not exist on type)' "$log_file" 2>/dev/null; then
    local errors
    errors=$(grep -E 'error TS[0-9]{4}:' "$log_file" 2>/dev/null | head -20 || echo "")
    local error_count
    error_count=$(echo "$errors" | grep -c 'error TS' 2>/dev/null || echo "0")
    local affected_files
    affected_files=$(echo "$errors" | grep -oE '[^ (]+\.(tsx?|jsx?)' | sort -u | head -10 || echo "")
    local error_summary
    error_summary=$(echo "$errors" | head -5 || echo "")
    jq -n \
      --arg error_count "$error_count" \
      --arg affected_files "$affected_files" \
      --arg error_summary "$error_summary" \
      '{error_count: $error_count, affected_files: ($affected_files | split("\n") | map(select(. != ""))), error_summary: $error_summary}'
  fi
}

detect_test_failure() {
  local log_file="$1"
  [[ -z "$log_file" || ! -f "$log_file" ]] && return

  local matched=false
  local test_framework=""

  if grep -qE '(Test Suites:.*failed|Tests:.*failed|FAIL .*(test|spec)\.)' "$log_file" 2>/dev/null; then
    matched=true
    test_framework="jest"
  elif grep -qE '(FAILURES!|PHPUnit|Tests: [0-9]+, Assertions: [0-9]+, Failures:)' "$log_file" 2>/dev/null; then
    matched=true
    test_framework="phpunit"
  elif grep -qiE '(vitest|✓.*✕|FAIL.*\.test\.|test failed)' "$log_file" 2>/dev/null; then
    matched=true
    test_framework="vitest"
  fi

  if [[ "$matched" == "true" ]]; then
    local failing_tests
    failing_tests=$(grep -E '(FAIL |✕ |✗ |FAILURES!)' "$log_file" 2>/dev/null | head -10 || echo "")
    local error_summary
    error_summary=$(grep -A 3 -E '(Error:|AssertionError|expect\(|Expected|Received|TypeError|ReferenceError)' "$log_file" 2>/dev/null | head -20 || echo "")
    local affected_files
    affected_files=$(grep -oE '[^ ]+\.(test|spec)\.(tsx?|jsx?|php)' "$log_file" 2>/dev/null | sort -u | head -10 || echo "")
    jq -n \
      --arg test_framework "$test_framework" \
      --arg failing_tests "$failing_tests" \
      --arg error_summary "$error_summary" \
      --arg affected_files "$affected_files" \
      '{test_framework: $test_framework, failing_tests: ($failing_tests | split("\n") | map(select(. != ""))), error_summary: $error_summary, affected_files: ($affected_files | split("\n") | map(select(. != "")))}'
  fi
}

detect_lockfile() {
  local log_file="$1"
  [[ -z "$log_file" || ! -f "$log_file" ]] && return

  if grep -qiE '(lockfile needs to be updated|yarn\.lock is out of date|frozen-lockfile.*error|npm ERR!.*npm ci|composer\.lock is out of date|--frozen-lockfile)' "$log_file" 2>/dev/null; then
    local lockfile_type="unknown"
    if grep -qi 'package-lock\|npm ci\|npm ERR' "$log_file" 2>/dev/null; then
      lockfile_type="npm"
    elif grep -qi 'yarn\.lock' "$log_file" 2>/dev/null; then
      lockfile_type="yarn"
    elif grep -qi 'pnpm-lock' "$log_file" 2>/dev/null; then
      lockfile_type="pnpm"
    elif grep -qi 'composer' "$log_file" 2>/dev/null; then
      lockfile_type="composer"
    fi
    jq -n --arg lockfile_type "$lockfile_type" '{lockfile_type: $lockfile_type}'
  fi
}

detect_translations() {
  local log_file="$1"
  [[ -z "$log_file" || ! -f "$log_file" ]] && return

  if grep -qiE '(Missing translation key|Translation key .* not found|i18n.*missing|translation.*missing)' "$log_file" 2>/dev/null; then
    local missing_keys
    missing_keys=$(grep -oE '(key|translation)[: ]+["'"'"']?[a-zA-Z0-9_./-]+["'"'"']?' "$log_file" 2>/dev/null | head -10 || echo "")
    jq -n --arg missing_keys "$missing_keys" \
      '{missing_keys: ($missing_keys | split("\n") | map(select(. != ""))), auto_fixable_via_skill: "repo translation workflow (see the repo CLAUDE.md)"}'
  fi
}

detect_build() {
  local log_file="$1"
  [[ -z "$log_file" || ! -f "$log_file" ]] && return

  if grep -qiE "(Module not found|Cannot find module|webpack.*error|rspack.*error|Build failed|ERROR in .*\.(tsx?|jsx?))" "$log_file" 2>/dev/null; then
    local missing_modules
    missing_modules=$(grep -oE "(Module not found|Cannot find module)[^'\"]*['\"][^'\"]+['\"]" "$log_file" 2>/dev/null | head -10 || echo "")
    local error_summary
    error_summary=$(grep -E '(ERROR in|Module not found|Cannot find module|Build failed|SyntaxError)' "$log_file" 2>/dev/null | head -10 || echo "")
    local affected_files
    affected_files=$(grep -oE '[^ ]+\.(tsx?|jsx?|css|scss)' "$log_file" 2>/dev/null | grep -v node_modules | sort -u | head -10 || echo "")
    jq -n \
      --arg missing_modules "$missing_modules" \
      --arg error_summary "$error_summary" \
      --arg affected_files "$affected_files" \
      '{missing_modules: ($missing_modules | split("\n") | map(select(. != ""))), error_summary: $error_summary, affected_files: ($affected_files | split("\n") | map(select(. != "")))}'
  fi
}

detect_infrastructure() {
  local log_file="$1"
  [[ -z "$log_file" || ! -f "$log_file" ]] && return

  if grep -qiE '(docker.*(timeout|pull.*failed|failed)|container.*exited|Connection refused|dependency failed to start|SpringApplication.*Application run failed|java\.net\.ConnectException|image pull|OCI runtime)' "$log_file" 2>/dev/null; then
    local error_summary
    error_summary=$(grep -iE '(docker|container|Connection refused|dependency failed|SpringApplication|ConnectException|image pull|OCI runtime)' "$log_file" 2>/dev/null | head -5 || echo "")
    jq -n --arg error_summary "$error_summary" '{error_summary: $error_summary, suggestion: "Re-run failed jobs: gh run rerun <run_id> --failed"}'
  fi
}

detect_phpstan() {
  local log_file="$1"
  [[ -z "$log_file" || ! -f "$log_file" ]] && return

  if grep -qiE '(phpstan|psalm|PHPStan|Found [0-9]+ errors?\b)' "$log_file" 2>/dev/null; then
    # Avoid false positive from phpcs "Found X errors affecting" (has "affecting")
    if grep -qiE '(phpstan|psalm|PHPStan)' "$log_file" 2>/dev/null || \
       (grep -qiE 'Found [0-9]+ errors?' "$log_file" 2>/dev/null && ! grep -qi 'affecting' "$log_file" 2>/dev/null); then
      local errors
      errors=$(grep -E '(--.*Line|ERROR|✗|Found [0-9]+ error)' "$log_file" 2>/dev/null | head -20 || echo "")
      local affected_files
      affected_files=$(grep -oE '[^ ]+\.php' "$log_file" 2>/dev/null | sort -u | head -10 || echo "")
      jq -n --arg errors "$errors" --arg affected_files "$affected_files" \
        '{errors: $errors, affected_files: ($affected_files | split("\n") | map(select(. != "")))}'
    fi
  fi
}

detect_security() {
  local log_file="$1"
  [[ -z "$log_file" || ! -f "$log_file" ]] && return

  if grep -qiE '(npm audit|vulnerabilit|high.*severity|critical.*severity|security.*advisory)' "$log_file" 2>/dev/null; then
    local vuln_summary
    vuln_summary=$(grep -iE '(vulnerabilit|high|critical|moderate|low.*severity|npm audit)' "$log_file" 2>/dev/null | head -10 || echo "")
    jq -n --arg vuln_summary "$vuln_summary" '{vulnerability_summary: $vuln_summary}'
  fi
}

detect_snapshot() {
  local log_file="$1"
  [[ -z "$log_file" || ! -f "$log_file" ]] && return

  if grep -qiE '(Snapshot Summary:.*failed|snapshots? (failed|obsolete|outdated)|toMatchSnapshot|toMatchInlineSnapshot.*Received)' "$log_file" 2>/dev/null; then
    local snapshot_count
    snapshot_count=$(grep -oE '[0-9]+ snapshots? failed' "$log_file" 2>/dev/null | grep -oE '[0-9]+' | head -1 || echo "0")
    local affected_files
    affected_files=$(grep -oE '[^ ]+\.(test|spec)\.(tsx?|jsx?)' "$log_file" 2>/dev/null | sort -u | head -10 || echo "")
    jq -n --arg snapshot_count "$snapshot_count" --arg affected_files "$affected_files" \
      '{snapshot_count: $snapshot_count, affected_files: ($affected_files | split("\n") | map(select(. != "")))}'
  fi
}

detect_stylelint() {
  local log_file="$1"
  [[ -z "$log_file" || ! -f "$log_file" ]] && return

  if grep -qiE '(stylelint|style lint|css.*lint.*(error|warning)|scss.*(error|warning).*lint)' "$log_file" 2>/dev/null; then
    local error_count
    error_count=$(grep -cE '(✖|error|warning)' "$log_file" 2>/dev/null || echo "0")
    local affected_files
    affected_files=$(grep -oE '[^ ]+\.(css|scss|less)' "$log_file" 2>/dev/null | sort -u | head -10 || echo "")
    jq -n --arg error_count "$error_count" --arg affected_files "$affected_files" \
      '{error_count: $error_count, affected_files: ($affected_files | split("\n") | map(select(. != "")))}'
  fi
}

# ============================================================
# Auto-fix functions
# Each returns 0 on success, 1 on failure/skip.
# Populates FILES_MODIFIED with changed files.
# ============================================================

fix_lint() {
  local pm
  pm=$(detect_package_manager)

  # Biome projects: `biome check --write` handles lint AND format in one pass
  if is_biome_project && has_npm_script "check:fix"; then
    $pm run check:fix 2>&1 || true
  elif is_biome_project; then
    npx @biomejs/biome check --write . 2>&1 || true
  elif has_npm_script "lint:fix"; then
    $pm run lint:fix 2>&1 || true
  elif has_npm_script "lint"; then
    $pm run lint -- --fix 2>&1 || true
  else
    return 1
  fi

  collect_and_stage_changes
}

fix_formatting() {
  local pm
  pm=$(detect_package_manager)

  # Prefer project scripts (tool-agnostic)
  if has_npm_script "format"; then
    $pm run format 2>&1 || true
  elif has_npm_script "format:fix"; then
    $pm run format:fix 2>&1 || true
  elif has_npm_script "format:write"; then
    $pm run format:write 2>&1 || true
  elif is_biome_project; then
    npx @biomejs/biome format --write . 2>&1 || true
  elif [[ -f ".prettierrc" ]] || [[ -f ".prettierrc.json" ]] || [[ -f ".prettierrc.js" ]] || \
       [[ -f ".prettierrc.yaml" ]] || [[ -f ".prettierrc.yml" ]] || \
       [[ -f "prettier.config.js" ]] || [[ -f "prettier.config.mjs" ]] || [[ -f "prettier.config.cjs" ]] || \
       (jq -e '.devDependencies["prettier"]' package.json > /dev/null 2>&1) || \
       (jq -e '.prettier' package.json > /dev/null 2>&1); then
    npx prettier --write . 2>&1 || true
  elif [[ -f "dprint.json" ]] || [[ -f "dprint.jsonc" ]] || \
       (jq -e '.devDependencies["dprint"]' package.json > /dev/null 2>&1); then
    npx dprint fmt 2>&1 || true
  else
    return 1
  fi

  collect_and_stage_changes
}

fix_php_codestyle() {
  if [[ -f "vendor/bin/php-cs-fixer" ]]; then
    php vendor/bin/php-cs-fixer fix 2>&1 || true
  elif [[ -f "vendor/bin/phpcbf" ]]; then
    php vendor/bin/phpcbf 2>&1 || true
  else
    return 1
  fi

  collect_and_stage_changes
}

fix_lockfile() {
  local details_json="$1"
  local lockfile_type
  lockfile_type=$(echo "$details_json" | jq -r '.lockfile_type')

  case "$lockfile_type" in
    npm)      npm install --package-lock-only 2>&1 || return 1 ;;
    yarn)     yarn install 2>&1 || return 1 ;;
    pnpm)     pnpm install --lockfile-only 2>&1 || return 1 ;;
    composer) composer update --lock 2>&1 || return 1 ;;
    *)        return 1 ;;
  esac

  collect_and_stage_changes
}

fix_build_deps() {
  local details_json="$1"
  local missing
  missing=$(echo "$details_json" | jq -r '.missing_modules[]?' 2>/dev/null | head -5)
  [[ -z "$missing" ]] && return 1

  local pm
  pm=$(detect_package_manager)
  $pm install 2>&1 || return 1

  collect_and_stage_changes
}

fix_snapshot() {
  local pm
  pm=$(detect_package_manager)

  if has_npm_script "test:update-snapshots"; then
    $pm run test:update-snapshots 2>&1 || true
  elif has_npm_script "test"; then
    $pm run test -- --updateSnapshot --passWithNoTests 2>&1 || true
  else
    return 1
  fi

  collect_and_stage_changes
}

fix_stylelint() {
  local pm
  pm=$(detect_package_manager)

  if has_npm_script "stylelint:fix"; then
    $pm run stylelint:fix 2>&1 || true
  elif has_npm_script "lint:css:fix"; then
    $pm run lint:css:fix 2>&1 || true
  elif command -v npx &>/dev/null && (jq -e '.devDependencies["stylelint"]' package.json > /dev/null 2>&1); then
    npx stylelint --fix "**/*.{css,scss,less}" 2>&1 || true
  else
    return 1
  fi

  collect_and_stage_changes
}

# ============================================================
# Main analysis loop
# ============================================================
analyze_and_fix_check() {
  local check_name="$1"
  local details_url="$2"
  local run_id
  run_id=$(extract_run_id "$details_url")

  local log_file
  log_file=$(fetch_failure_logs "$check_name" "$details_url")

  local category="unknown"
  local auto_fixable=false
  local fix_applied=false
  local fix_description=""
  local diagnosis="{}"
  local files_modified="[]"
  local detect_result=""

  # Try each detector in priority order (most specific first)
  if [[ -n "$log_file" ]] && [[ -f "$log_file" ]]; then

    detect_result=$(detect_infrastructure "$log_file" || echo "")
    if [[ -n "$detect_result" ]]; then
      category="infrastructure"
      diagnosis="$detect_result"
    fi

    if [[ "$category" == "unknown" ]]; then
      detect_result=$(detect_lint "$log_file" || echo "")
      if [[ -n "$detect_result" ]]; then
        category="lint"
        auto_fixable=true
        diagnosis="$detect_result"
      fi
    fi

    if [[ "$category" == "unknown" ]]; then
      detect_result=$(detect_formatting "$log_file" || echo "")
      if [[ -n "$detect_result" ]]; then
        category="formatting"
        auto_fixable=true
        diagnosis="$detect_result"
      fi
    fi

    if [[ "$category" == "unknown" ]]; then
      detect_result=$(detect_php_codestyle "$log_file" || echo "")
      if [[ -n "$detect_result" ]]; then
        category="php_codestyle"
        auto_fixable=true
        diagnosis="$detect_result"
      fi
    fi

    if [[ "$category" == "unknown" ]]; then
      detect_result=$(detect_lockfile "$log_file" || echo "")
      if [[ -n "$detect_result" ]]; then
        category="lockfile"
        auto_fixable=true
        diagnosis="$detect_result"
      fi
    fi

    if [[ "$category" == "unknown" ]]; then
      detect_result=$(detect_typescript "$log_file" || echo "")
      if [[ -n "$detect_result" ]]; then
        category="typescript"
        diagnosis="$detect_result"
      fi
    fi

    if [[ "$category" == "unknown" ]]; then
      detect_result=$(detect_test_failure "$log_file" || echo "")
      if [[ -n "$detect_result" ]]; then
        category="test_failure"
        diagnosis="$detect_result"
      fi
    fi

    if [[ "$category" == "unknown" ]]; then
      detect_result=$(detect_translations "$log_file" || echo "")
      if [[ -n "$detect_result" ]]; then
        category="translations"
        diagnosis="$detect_result"
      fi
    fi

    if [[ "$category" == "unknown" ]]; then
      detect_result=$(detect_build "$log_file" || echo "")
      if [[ -n "$detect_result" ]]; then
        category="build"
        diagnosis="$detect_result"
      fi
    fi

    if [[ "$category" == "unknown" ]]; then
      detect_result=$(detect_phpstan "$log_file" || echo "")
      if [[ -n "$detect_result" ]]; then
        category="phpstan"
        diagnosis="$detect_result"
      fi
    fi

    if [[ "$category" == "unknown" ]]; then
      detect_result=$(detect_security "$log_file" || echo "")
      if [[ -n "$detect_result" ]]; then
        category="security"
        diagnosis="$detect_result"
      fi
    fi

    if [[ "$category" == "unknown" ]]; then
      detect_result=$(detect_snapshot "$log_file" || echo "")
      if [[ -n "$detect_result" ]]; then
        category="snapshot"
        auto_fixable=true
        diagnosis="$detect_result"
      fi
    fi

    if [[ "$category" == "unknown" ]]; then
      detect_result=$(detect_stylelint "$log_file" || echo "")
      if [[ -n "$detect_result" ]]; then
        category="stylelint"
        auto_fixable=true
        diagnosis="$detect_result"
      fi
    fi
  fi

  # Attempt auto-fix if applicable and not dry-run
  if [[ "$auto_fixable" == "true" ]] && [[ "$DRY_RUN" == "false" ]]; then
    local pre_fix_files=("${FILES_MODIFIED_ALL[@]}")
    case "$category" in
      lint)
        if fix_lint; then
          fix_applied=true
          fix_description="Ran lint:fix — auto-fixed lint violations"
        fi
        ;;
      formatting)
        if fix_formatting; then
          fix_applied=true
          local formatter
          formatter=$(echo "$diagnosis" | jq -r '.formatter // "detected"')
          fix_description="Ran format fix ($formatter) — auto-fixed formatting"
        fi
        ;;
      php_codestyle)
        if fix_php_codestyle; then
          fix_applied=true
          fix_description="Ran PHP code style fixer — auto-fixed violations"
        fi
        ;;
      lockfile)
        if fix_lockfile "$diagnosis"; then
          fix_applied=true
          local lt
          lt=$(echo "$diagnosis" | jq -r '.lockfile_type')
          fix_description="Regenerated $lt lockfile"
        fi
        ;;
      snapshot)
        if fix_snapshot; then
          fix_applied=true
          fix_description="Updated test snapshots"
        fi
        ;;
      stylelint)
        if fix_stylelint; then
          fix_applied=true
          fix_description="Ran stylelint --fix — auto-fixed CSS/SCSS violations"
        fi
        ;;
    esac

    # Capture files modified by this specific fix
    if [[ "$fix_applied" == "true" ]]; then
      local new_files=()
      for f in "${FILES_MODIFIED_ALL[@]}"; do
        local is_old=false
        for pf in "${pre_fix_files[@]+"${pre_fix_files[@]}"}"; do
          if [[ "$f" == "$pf" ]]; then is_old=true; break; fi
        done
        if [[ "$is_old" == "false" ]]; then
          new_files+=("$f")
        fi
      done
      files_modified=$(printf '%s\n' "${new_files[@]+"${new_files[@]}"}" | jq -R . | jq -s .)
    fi
  fi

  # Build verbose log excerpt if requested
  local log_excerpt=""
  if [[ "$VERBOSE" == "true" ]] && [[ -n "$log_file" ]] && [[ -f "$log_file" ]]; then
    log_excerpt=$(tail -100 "$log_file" | head -50)
  fi

  # Generate suggested commit message for auto-fixes
  local suggested_commit_msg=""
  if [[ "$fix_applied" == "true" ]]; then
    case "$category" in
      lint)           suggested_commit_msg="fix: auto-fix lint violations" ;;
      formatting)     suggested_commit_msg="style: auto-fix formatting" ;;
      php_codestyle)  suggested_commit_msg="style: auto-fix PHP code style violations" ;;
      lockfile)       suggested_commit_msg="chore: regenerate lockfile" ;;
      snapshot)       suggested_commit_msg="test: update snapshots" ;;
      stylelint)      suggested_commit_msg="style: auto-fix CSS/SCSS lint violations" ;;
    esac
  fi

  # Build failure JSON entry
  local failure_json
  failure_json=$(jq -n \
    --arg check_name "$check_name" \
    --arg run_id "${run_id:-}" \
    --arg category "$category" \
    --argjson auto_fixable "$auto_fixable" \
    --argjson fix_applied "$fix_applied" \
    --arg fix_description "$fix_description" \
    --arg suggested_commit_msg "$suggested_commit_msg" \
    --argjson files_modified "${files_modified:-[]}" \
    --argjson diagnosis "${diagnosis:-"{}"}" \
    --arg log_excerpt "$log_excerpt" \
    '{
      check_name: $check_name,
      run_id: $run_id,
      category: $category,
      auto_fixable: $auto_fixable,
      fix_applied: $fix_applied,
      fix_description: $fix_description,
      suggested_commit_msg: $suggested_commit_msg,
      files_modified: $files_modified,
      diagnosis: $diagnosis
    } + (if $log_excerpt != "" then {log_excerpt: $log_excerpt} else {} end)')

  FAILURES_JSON=$(echo "$FAILURES_JSON" | jq --argjson entry "$failure_json" '. + [$entry]')

  # Track actions and attention items
  if [[ "$fix_applied" == "true" ]]; then
    ACTIONS_TAKEN+=("$fix_description")
  elif [[ "$auto_fixable" == "true" ]] && [[ "$DRY_RUN" == "true" ]]; then
    ACTIONS_TAKEN+=("[dry-run] Would fix: $category ($check_name)")
  fi

  if [[ "$fix_applied" == "false" ]]; then
    local attention_msg="$check_name ($category)"
    if [[ "$category" == "infrastructure" ]]; then
      attention_msg="$check_name: infrastructure failure — consider re-running with gh run rerun ${run_id:-} --failed"
    elif [[ "$category" == "translations" ]]; then
      attention_msg="$check_name: missing translations — use the repo's translation workflow (see its CLAUDE.md)"
    fi
    NEEDS_ATTENTION+=("$attention_msg")
  fi
}

# ============================================================
# Output rendering
# ============================================================
render_json() {
  local actions_json
  actions_json=$(printf '%s\n' "${ACTIONS_TAKEN[@]+"${ACTIONS_TAKEN[@]}"}" | jq -R . | jq -s .)
  local attention_json
  attention_json=$(printf '%s\n' "${NEEDS_ATTENTION[@]+"${NEEDS_ATTENTION[@]}"}" | jq -R . | jq -s .)

  jq -n \
    --arg url "$PR_URL" \
    --arg repo "$PR_REPO" \
    --argjson number "$PR_NUMBER" \
    --arg branch "$PR_BRANCH" \
    --arg head_sha "$PR_HEAD_SHA" \
    --argjson total "$TOTAL_CHECKS" \
    --argjson passing "$PASSING_CHECKS" \
    --argjson failing "$FAILING_CHECKS" \
    --argjson pending "$PENDING_CHECKS" \
    --argjson failures "$FAILURES_JSON" \
    --argjson actions "$actions_json" \
    --argjson needs_attention "$attention_json" \
    --argjson dry_run "$DRY_RUN" \
    '{
      pr: { url: $url, repo: $repo, number: $number, branch: $branch, head_sha: $head_sha },
      checks: { total: $total, passing: $passing, failing: $failing, pending: $pending },
      failures: $failures,
      actions_taken: $actions,
      needs_attention: $needs_attention,
      dry_run: $dry_run
    }'
}

render_human() {
  echo ""
  echo "=== PR Check Report ==="
  echo "PR:     $PR_URL"
  echo "Branch: $PR_BRANCH"
  echo "SHA:    $PR_HEAD_SHA"
  echo ""
  echo "Checks: $TOTAL_CHECKS total, $PASSING_CHECKS passing, $FAILING_CHECKS failing, $PENDING_CHECKS pending"
  echo ""

  if [[ "$FAILING_CHECKS" -eq 0 ]]; then
    echo "All checks passing!"
    return
  fi

  echo "--- Failures ---"
  echo "$FAILURES_JSON" | jq -r '.[] |
    "[\(.category)] \(.check_name)" +
    (if .fix_applied then " ✅ FIXED: \(.fix_description)" else "" end) +
    (if (.auto_fixable and (.fix_applied | not)) then " ⚡ auto-fixable (dry-run)" else "" end) +
    (if ((.auto_fixable | not) and (.fix_applied | not)) then " ❌ needs attention" else "" end)'
  echo ""

  if [[ ${#ACTIONS_TAKEN[@]} -gt 0 ]]; then
    echo "--- Actions Taken ---"
    for a in "${ACTIONS_TAKEN[@]}"; do
      echo "  • $a"
    done
    echo ""
  fi

  if [[ ${#NEEDS_ATTENTION[@]} -gt 0 ]]; then
    echo "--- Needs Attention ---"
    for n in "${NEEDS_ATTENTION[@]}"; do
      echo "  • $n"
    done
    echo ""
  fi
}

# ============================================================
# Main
# ============================================================
main() {
  parse_args "$@"
  validate_prerequisites
  extract_repo_and_number
  fetch_pr_metadata

  if ! $JSON_OUTPUT; then
    echo "Fetching check statuses for PR #$PR_NUMBER ($PR_REPO)..."
  fi

  fetch_check_statuses

  if [[ "$FAILING_CHECKS" -eq 0 ]]; then
    if $JSON_OUTPUT; then
      render_json
    else
      echo "All $TOTAL_CHECKS checks are passing!"
    fi
    exit 0
  fi

  if ! $JSON_OUTPUT; then
    echo "Found $FAILING_CHECKS failing check(s). Analyzing..."
  fi

  while IFS= read -r check_line; do
    local name details_url
    name=$(echo "$check_line" | jq -r '.name')
    details_url=$(echo "$check_line" | jq -r '.link')
    analyze_and_fix_check "$name" "$details_url"
  done < "$TMPDIR_BASE/failing_checks.jsonl"

  if $JSON_OUTPUT; then
    render_json
  else
    render_human
  fi
}

main "$@"
