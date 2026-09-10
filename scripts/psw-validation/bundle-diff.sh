#!/usr/bin/env bash
# Build payment-sdk, payment-tokenization and pay-by-link in two checkouts of
# payment-sdk-workspaces and compare what actually ships.
#
# Two comparisons per webpack package:
#   1. Source-map sourcesContent diff: which source files inside the bundle
#      changed (exact; webpack is run once more with --devtool source-map so the
#      map exists even where the package config disables it).
#   2. Normalised bundle diff: prettier-formatted dist JS with hashes and
#      test-id lines removed, then `diff -r`. Residual lines are what a consumer
#      would see change.
# pay-by-link (rsbuild) gets comparison 2 only.
#
# Usage: bundle-diff.sh <base_checkout> <head_checkout> <out_dir>
# Both checkouts must already have node_modules installed.

set -euo pipefail

BASE_DIR="${1:?base checkout}"
HEAD_DIR="${2:?head checkout}"
OUT="${3:?out dir}"
HERE="$(cd "$(dirname "$0")" && pwd)"
PKGS="payment-sdk payment-tokenization pay-by-link"
TEST_ID_RE='data-testid|TEST_IDS|testIds|psdk-|ptok-'

mkdir -p "$OUT/report"

# rsbuild (pay-by-link) writes to build/, webpack packages to dist/.
dist_dir() {
  case "$1" in
    pay-by-link) echo "build" ;;
    *) echo "dist" ;;
  esac
}

build_side() {
  local dir="$1" side="$2"
  echo "== building $side ($dir)"
  (cd "$dir" && npx turbo run build \
      --filter=@cloudbeds/payment-sdk --filter=@cloudbeds/payment-tokenization --filter=pay-by-link \
      --output-logs=errors-only) > "$OUT/report/build-$side.log" 2>&1 || {
    echo "build failed for $side, see $OUT/report/build-$side.log"; exit 1; }
  # Re-emit webpack bundles with a source map so sourcesContent can be compared.
  for p in payment-sdk payment-tokenization; do
    (cd "$dir/packages/$p" && npx webpack --config webpack.config.js --devtool source-map \
        > "$OUT/report/webpack-map-$side-$p.log" 2>&1) || echo "  (map re-emit failed for $p on $side)"
  done
}

normalise() {
  local dir="$1" side="$2"
  for p in $PKGS; do
    local src="$dir/packages/$p/$(dist_dir "$p")" dst="$OUT/norm/$side/$p"
    rm -rf "$dst"; mkdir -p "$dst"
    [ -d "$src" ] || { echo "  no dist for $p on $side"; continue; }
    (cd "$src" && find . -type f \( -name '*.js' -o -name '*.css' -o -name '*.html' -o -name '*.json' \) \
        ! -name '*.map' ! -name '*.LICENSE.txt' -print0) |
    while IFS= read -r -d '' f; do
      # Strip 8-20 hex content hashes from file names so renamed chunks line up.
      local rel; rel="$(printf '%s' "$f" | sed -E 's/\.[0-9a-f]{8,20}\././g')"
      mkdir -p "$dst/$(dirname "$rel")"
      case "$f" in
        *.js)
          (cd "$src" && "$HEAD_DIR/node_modules/.bin/prettier" --parser babel --print-width 100 "$f" 2>/dev/null \
             || cat "$f") | sed -E 's/[0-9a-f]{8,20}\.(js|css)/HASH.\1/g' | grep -Ev "$TEST_ID_RE" > "$dst/$rel" ;;
        *)
          sed -E 's/[0-9a-f]{8,20}\.(js|css)/HASH.\1/g' "$src/$f" | grep -Ev "$TEST_ID_RE" > "$dst/$rel" || true ;;
      esac
    done
  done
}

build_side "$BASE_DIR" base
build_side "$HEAD_DIR" head
echo "== normalising"
normalise "$BASE_DIR" base
normalise "$HEAD_DIR" head

SUMMARY="$OUT/report/summary.md"
{
  echo "# Bundle diff: $(git -C "$BASE_DIR" rev-parse --short HEAD) (base) vs $(git -C "$HEAD_DIR" rev-parse --short HEAD) (head)"
  echo
  echo "Generated $(date -u +%Y-%m-%dT%H:%MZ) by scripts/psw-validation/bundle-diff.sh"
  echo
  for p in $PKGS; do
    echo "## $p"
    echo
    dd="$(dist_dir "$p")"
    bs="$(du -sk "$BASE_DIR/packages/$p/$dd" 2>/dev/null | cut -f1)"; hs="$(du -sk "$HEAD_DIR/packages/$p/$dd" 2>/dev/null | cut -f1)"
    echo "dist size: base ${bs:-?} kB, head ${hs:-?} kB"
    echo
    if diff -rq "$OUT/norm/base/$p" "$OUT/norm/head/$p" > "$OUT/report/$p.files.txt" 2>&1; then
      echo "Normalised dist identical (hashes and test-id lines removed)."
    else
      diff -ru "$OUT/norm/base/$p" "$OUT/norm/head/$p" > "$OUT/report/$p.diff" 2>&1 || true
      added="$(grep -c '^+[^+]' "$OUT/report/$p.diff" || true)"; removed="$(grep -c '^-[^-]' "$OUT/report/$p.diff" || true)"
      echo "Normalised dist differs: $(grep -c '^Files ' "$OUT/report/$p.files.txt" || true) changed file(s), $(grep -c '^Only in' "$OUT/report/$p.files.txt" || true) added/removed; residual +$added / -$removed lines (report/$p.diff)."
    fi
    echo
    if [ -f "$BASE_DIR/packages/$p/dist/index.js.map" ] && [ -f "$HEAD_DIR/packages/$p/dist/index.js.map" ]; then
      echo "### Source files inside the bundle (from source maps)"
      echo
      node "$HERE/sourcemap-diff.mjs" "$BASE_DIR/packages/$p/dist/index.js.map" "$HEAD_DIR/packages/$p/dist/index.js.map" \
        --out "$OUT/report/$p.sourcemap.md" > /dev/null
      cat "$OUT/report/$p.sourcemap.md"
      echo
    fi
  done
} > "$SUMMARY"

cat "$SUMMARY"
echo
echo "Full reports in $OUT/report"
