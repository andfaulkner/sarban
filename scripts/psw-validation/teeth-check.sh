#!/usr/bin/env bash
# "Do the tests have teeth?" For each behaviour change in a payment-sdk-workspaces
# branch, revert just that change (test-id-only hunks are kept), rebuild the
# package, run the package's tier 1 Playwright project and its Jest suite, and
# record what goes red. A change whose revert stays green has no test guarding it.
#
# Runs inside a scratch worktree of the branch head so the real checkout is never
# modified. The worktree must have node_modules installed and Playwright browsers
# available.
#
# Usage: teeth-check.sh <head_worktree> <base_ref> <out_dir> [group-name ...]
# Checks are defined in CHECKS below as: name|package|playwright-project|files...

set -uo pipefail

WT="${1:?head worktree}"
BASE_REF="${2:?base ref}"
OUT="${3:?out dir}"
shift 3
ONLY=("$@")

TEST_ID_RE='data-testid|TEST_IDS|[Tt]est ?[Ii][Dd]s?|psdk-|ptok-'
E2E="$WT/packages/e2e-tests"
mkdir -p "$OUT"

# name|package dir|playwright project|space-separated files
CHECKS=(
  "creditcard-submit-resolves|payment-sdk|payment-sdk|packages/payment-sdk/src/components/payment-methods/CreditCard/CreditCardForm.tsx"
  "mapping-per-env-fallback|payment-sdk|payment-sdk|packages/payment-sdk/src/queries/useMappingService.ts"
  "bankform-promise-and-paymethod|payment-sdk|payment-sdk|packages/payment-sdk/src/components/payment-methods/Bank/BankForm.tsx"
  # Test hooks with DOM effects (hidden loading div, wrapper div, test ids), not a
  # logic fix. Reverting them fails selector-based tests, which proves little.
  "paymentelement-dom-test-hooks|payment-sdk|payment-sdk|packages/payment-sdk/src/components/payment-element/PaymentElement.tsx packages/payment-sdk/src/components/payment-methods/CreditCard/GenericCardForm.tsx"
  # One feature across four files: the 401 -> onAuthExpired path plus the
  # validateOnBlur passthrough. Partial reverts do not compile.
  "onauthexpired-401-validateonblur|payment-tokenization|tokenization|packages/payment-tokenization/src/hooks/useGateway.ts packages/payment-tokenization/src/@types/gateway.ts packages/payment-tokenization/src/components/CardTokenForm.tsx packages/payment-tokenization/src/components/PaymentCardForm.tsx"
)

# Build a reverse patch of the branch's changes to the given files, dropping
# hunks whose changed lines are all test-id lines, then apply it.
revert_behaviour() {
  local patch="$OUT/$1.reverse.patch"; shift
  : > "$patch"
  for f in "$@"; do
    git -C "$WT" diff -U0 "$BASE_REF" HEAD -- "$f" | awk -v re="$TEST_ID_RE" '
      function flush() {
        if (hunk != "" && keep) out = out hunk
        hunk = ""; keep = 0
      }
      /^diff --git/ { flush(); if (header != "") printf "%s%s", header, out; header = ""; out = ""; }
      /^(diff --git|index |--- |\+\+\+ )/ { header = header $0 "\n"; next }
      /^@@/ { flush(); hunk = $0 "\n"; next }
      # A hunk is behaviour only if some changed line is neither a test-id line
      # nor pure punctuation/whitespace (closing braces of a test-id block).
      /^[+-]/ { hunk = hunk $0 "\n"; if ($0 !~ re && $0 !~ /^[+-][[:space:]]*[][{}();,]*[[:space:]]*$/) keep = 1; next }
      { hunk = hunk $0 "\n" }
      END { flush(); if (header != "") printf "%s%s", header, out }
    ' >> "$patch"
  done
  if [ ! -s "$patch" ]; then echo "  no behaviour hunks found"; return 1; fi
  if ! git -C "$WT" apply -R --unidiff-zero "$patch"; then
    echo "  filtered reverse patch did not apply; falling back to whole-file revert"
    git -C "$WT" checkout "$BASE_REF" -- "$@"
  fi
}

build_pkg() {
  local pkg="$1" name
  name="$(node -p "require('$WT/packages/$pkg/package.json').name")"
  (cd "$WT" && npx turbo run build --filter="$name" --output-logs=errors-only) > "$OUT/$2.build.log" 2>&1 || return 1
  (cd "$E2E" && npm run build:harness) > "$OUT/$2.harness.log" 2>&1 || return 1
}

# Both reporters colour their output and the line reporter overwrites lines with
# cursor codes, so strip escapes into a .txt copy before matching anything.
strip_ansi() { perl -pe 's/\e\[[0-9;]*[A-Za-z]//g' "$1" > "${1%.log}.txt"; }

run_tests() {
  local pkg="$1" project="$2" tag="$3"
  (cd "$E2E" && npx playwright test --project="$project" --reporter=line --workers=2) > "$OUT/$tag.e2e.log" 2>&1
  (cd "$WT/packages/$pkg" && npx jest --silent --ci 2>&1 | tail -40) > "$OUT/$tag.jest.log" 2>&1
  strip_ansi "$OUT/$tag.e2e.log"; strip_ansi "$OUT/$tag.jest.log"
  local e2e jest
  e2e="$(grep -oE '[0-9]+ (passed|failed|flaky|skipped|did not run)' "$OUT/$tag.e2e.txt" | tr '\n' ' ')"
  jest="$(grep -E '^Tests:' "$OUT/$tag.jest.txt" | tr -s ' ')"
  echo "e2e: ${e2e:-no summary}| ${jest:-jest: no summary}"
}

failing_names() {
  grep -E '^\s*[0-9]+\) \[' "${1%.log}.txt" | sed -E 's/^\s*[0-9]+\) //' | cut -c1-160
  grep -E '^\s*● ' "${2%.log}.txt" | sed -E 's/^\s*● //' | grep -v '›' | sort -u | cut -c1-160
}

git -C "$WT" checkout -q -- . 2>/dev/null || true
if [ -n "$(git -C "$WT" status --porcelain)" ]; then echo "worktree not clean: $WT"; exit 1; fi

SUMMARY="$OUT/summary.md"
{
  echo "# Teeth check: $(git -C "$WT" rev-parse --short HEAD) vs $(git -C "$WT" rev-parse --short "$BASE_REF")"
  echo
  echo "Generated $(date -u +%Y-%m-%dT%H:%MZ) by scripts/psw-validation/teeth-check.sh. Each row reverts one behaviour change (test-id hunks kept), rebuilds, and runs the package's tier 1 project plus Jest."
  echo
  echo "| Group | Files reverted | Result with the fix reverted | Failing tests |"
  echo "| --- | --- | --- | --- |"
} > "$SUMMARY"

echo "== baseline (nothing reverted)"
for pkg_proj in "payment-sdk|payment-sdk" "payment-tokenization|tokenization"; do
  pkg="${pkg_proj%|*}"; proj="${pkg_proj#*|}"
  build_pkg "$pkg" "baseline-$pkg" || { echo "baseline build failed for $pkg"; exit 1; }
  res="$(run_tests "$pkg" "$proj" "baseline-$pkg")"
  echo "  $pkg: $res"
  echo "| baseline ($pkg) | none | $res | |" >> "$SUMMARY"
done

for g in "${CHECKS[@]}"; do
  IFS='|' read -r name pkg proj files <<< "$g"
  if [ ${#ONLY[@]} -gt 0 ] && ! printf '%s\n' "${ONLY[@]}" | grep -qx "$name"; then continue; fi
  echo "== $name"
  # shellcheck disable=SC2086
  if ! revert_behaviour "$name" $files; then
    echo "| $name | $files | skipped: no behaviour hunks | |" >> "$SUMMARY"; continue
  fi
  if ! build_pkg "$pkg" "$name"; then
    res="build FAILED with the change reverted (see $name.build.log)"
    echo "  $res"
    echo "| $name | $files | $res | |" >> "$SUMMARY"
  else
    res="$(run_tests "$pkg" "$proj" "$name")"
    echo "  $res"
    names="$(failing_names "$OUT/$name.e2e.log" "$OUT/$name.jest.log" | head -8 | sed 's/|/\\|/g' | paste -sd ';' - | sed 's/;/<br>/g')"
    echo "| $name | $files | $res | ${names:-none} |" >> "$SUMMARY"
  fi
  git -C "$WT" checkout -q -- .
  [ -z "$(git -C "$WT" status --porcelain)" ] || { echo "worktree dirty after restore"; exit 1; }
done

# The last group left dist/ built from reverted source; put the head build back
# so the worktree is safe to reuse.
echo "== rebuilding head"
build_pkg payment-sdk final-payment-sdk && build_pkg payment-tokenization final-payment-tokenization \
  || echo "  final rebuild failed; rebuild before reusing $WT"

echo
cat "$SUMMARY"
