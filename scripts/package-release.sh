#!/usr/bin/env bash
# package-release.sh: build the files of a GitHub release into one folder.
#
#   scripts/package-release.sh [--tag vX.Y.Z] [--out DIR] [--source-root DIR]
#   ./sb package [same options]
#
# Writes <out>/sarban (the single-file bundle, built with --release so it
# carries the tag and no source checkout), <out>/install.sh and
# <out>/SHA256SUMS for both. The build refuses a payload file that is
# untracked or differs from HEAD, so commit first.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TAG=""
OUT=""
SOURCE_ROOT=""

usage() {
  cat <<'EOF'
package-release.sh: build sarban, install.sh and SHA256SUMS for a release

Usage: scripts/package-release.sh [--tag vX.Y.Z] [--out DIR] [--source-root DIR]
       ./sb package [same options]

Options:
  --tag vX.Y.Z       the release tag (default: v + the version in package.json)
  --out DIR          where the three files go (default: <source root>/dist)
  --source-root DIR  the git checkout to pack (default: the one this script is in)
  -h, --help         this text
EOF
}

die() { printf 'package-release: %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --tag) [ $# -ge 2 ] || die "--tag needs a value"; TAG="$2"; shift 2 ;;
    --tag=*) TAG="${1#*=}"; shift ;;
    --out) [ $# -ge 2 ] || die "--out needs a value"; OUT="$2"; shift 2 ;;
    --out=*) OUT="${1#*=}"; shift ;;
    --source-root) [ $# -ge 2 ] || die "--source-root needs a value"; SOURCE_ROOT="$2"; shift 2 ;;
    --source-root=*) SOURCE_ROOT="${1#*=}"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; die "unknown option: $1" ;;
  esac
done

SOURCE_ROOT="$(cd "${SOURCE_ROOT:-$SCRIPT_DIR/..}" && pwd -P)" || die "no such folder: $SOURCE_ROOT"
[ -f "$SOURCE_ROOT/scripts/sbagents-install.py" ] \
  || die "$SOURCE_ROOT is not a Sarban checkout (no scripts/sbagents-install.py)"
[ -f "$SOURCE_ROOT/scripts/install.sh" ] || die "$SOURCE_ROOT/scripts/install.sh is missing"

if [ -z "$TAG" ]; then
  version="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' \
    "$SOURCE_ROOT/package.json" 2>/dev/null)" || die "cannot read the version in $SOURCE_ROOT/package.json"
  TAG="v$version"
fi

OUT="${OUT:-$SOURCE_ROOT/dist}"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"

# Never leave files of an older build beside a failed one.
rm -f "$OUT/sarban" "$OUT/install.sh" "$OUT/SHA256SUMS"

python3 "$SOURCE_ROOT/scripts/sbagents-install.py" --build-only --release "$TAG" \
  --source-root "$SOURCE_ROOT" --output "$OUT/sarban"

cp "$SOURCE_ROOT/scripts/install.sh" "$OUT/install.sh"
chmod 755 "$OUT/install.sh"

sums_tmp="$OUT/.SHA256SUMS.tmp-$$"
if command -v shasum >/dev/null 2>&1; then
  (cd "$OUT" && shasum -a 256 sarban install.sh) > "$sums_tmp"
elif command -v sha256sum >/dev/null 2>&1; then
  (cd "$OUT" && sha256sum sarban install.sh) > "$sums_tmp"
else
  rm -f "$sums_tmp"
  die "needs shasum or sha256sum"
fi
mv "$sums_tmp" "$OUT/SHA256SUMS"

printf 'Release %s in %s:\n' "$TAG" "$OUT"
sed 's/^/  /' "$OUT/SHA256SUMS"
