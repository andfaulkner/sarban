#!/usr/bin/env bash
# install.sh: install the `sarban` command from a GitHub release.
#
#   curl -fsSL https://github.com/andfaulkner/sarban/releases/latest/download/install.sh | bash
#
# It downloads the release's `sarban` file and SHA256SUMS into a new temp
# folder, checks the sum, then runs `python3 <temp>/sarban install`, which puts
# sbagents and the sarban link in the bin folder.
#
# Keep this file bash 3.2 safe (macOS /bin/bash): no associative arrays, no
# ${var,,}, no mapfile, no |&, no negative array indexes.

set -euo pipefail

REPO="${SARBAN_REPO:-andfaulkner/sarban}"
VERSION=""
BIN_DIR=""
FROM=""
FORCE=0
MIN_PY_MAJOR=3
MIN_PY_MINOR=10

usage() {
  cat <<EOF
install.sh: install the sarban command from a GitHub release

Usage:
  curl -fsSL https://github.com/${REPO}/releases/latest/download/install.sh | bash
  install.sh [--version vX.Y.Z] [--bin-dir DIR] [--from DIR_OR_URL] [--force] [-h]

Options:
  --version vX.Y.Z  that release (default: the latest)
  --bin-dir DIR     where sbagents and sarban go (default: ~/.local/bin)
  --from DIR|URL    take sarban and SHA256SUMS from a local folder or another
                    base URL instead of the GitHub release
  --force           move aside a file in the bin folder that is not ours
  -h, --help        this text

Environment:
  SARBAN_REPO       the GitHub repo to download from (default: andfaulkner/sarban)
EOF
}

say() { printf '%s\n' "$*"; }
die() { printf 'install.sh: %s\n' "$*" >&2; exit 1; }

need_value() {
  # $1 option name, $2 count of arguments left after it
  [ "$2" -ge 1 ] || die "$1 needs a value (see --help)"
}

while [ $# -gt 0 ]; do
  case "$1" in
    --version) need_value "$1" $(($# - 1)); VERSION="$2"; shift 2 ;;
    --version=*) VERSION="${1#*=}"; shift ;;
    --bin-dir) need_value "$1" $(($# - 1)); BIN_DIR="$2"; shift 2 ;;
    --bin-dir=*) BIN_DIR="${1#*=}"; shift ;;
    --from) need_value "$1" $(($# - 1)); FROM="$2"; shift 2 ;;
    --from=*) FROM="${1#*=}"; shift ;;
    --force) FORCE=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; die "unknown option: $1" ;;
  esac
done

# ── python3 3.10 or newer ──────────────────────────────────────────────────

command -v python3 >/dev/null 2>&1 \
  || die "sarban needs python3 ${MIN_PY_MAJOR}.${MIN_PY_MINOR} or newer on PATH (found none)"
PY_VERSION="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || true)"
py_major="${PY_VERSION%%.*}"
py_minor="${PY_VERSION#*.}"
case "$py_major$py_minor" in
  ''|*[!0-9]*) die "sarban needs python3 ${MIN_PY_MAJOR}.${MIN_PY_MINOR} or newer on PATH (cannot read its version)" ;;
esac
if [ "$py_major" -lt "$MIN_PY_MAJOR" ] \
   || { [ "$py_major" -eq "$MIN_PY_MAJOR" ] && [ "$py_minor" -lt "$MIN_PY_MINOR" ]; }; then
  die "sarban needs python3 ${MIN_PY_MAJOR}.${MIN_PY_MINOR} or newer on PATH (found $PY_VERSION)"
fi

# ── Where the files come from ──────────────────────────────────────────────

if [ -n "$VERSION" ]; then
  case "$VERSION" in v*) ;; *) VERSION="v$VERSION" ;; esac
fi

LOCAL_DIR=""
BASE_URL=""
if [ -n "$FROM" ]; then
  if [ -d "$FROM" ]; then
    LOCAL_DIR="$(cd "$FROM" && pwd)"
  else
    BASE_URL="${FROM%/}"
  fi
elif [ -n "$VERSION" ]; then
  BASE_URL="https://github.com/${REPO}/releases/download/${VERSION}"
else
  BASE_URL="https://github.com/${REPO}/releases/latest/download"
fi

TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/sarban-install.XXXXXX")"
cleanup() { rm -rf "$TMP_DIR"; }
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

fetch() {
  # $1 file name: copy or download it into the temp folder.
  local name="$1"
  if [ -n "$LOCAL_DIR" ]; then
    [ -f "$LOCAL_DIR/$name" ] || die "$LOCAL_DIR/$name does not exist"
    cp "$LOCAL_DIR/$name" "$TMP_DIR/$name"
    return
  fi
  local url="$BASE_URL/$name"
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL --retry 2 -o "$TMP_DIR/$name" "$url" || die "could not download $url"
  elif command -v wget >/dev/null 2>&1; then
    wget -q -O "$TMP_DIR/$name" "$url" || die "could not download $url"
  else
    die "needs curl or wget to download $url"
  fi
}

sha256_of() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk '{print $1}'
  elif command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    die "needs shasum or sha256sum to check the download"
  fi
}

say "Getting sarban from ${LOCAL_DIR:-$BASE_URL}"
fetch sarban
fetch SHA256SUMS

# ── Check the sum ──────────────────────────────────────────────────────────

# A line is "<sum>  <name>" (or "<sum> *<name>" in binary mode).
want="$(awk '$2 == "sarban" || $2 == "*sarban" { print $1; exit }' "$TMP_DIR/SHA256SUMS")"
[ -n "$want" ] || die "SHA256SUMS has no line for sarban"
got="$(sha256_of "$TMP_DIR/sarban")"
[ -n "$got" ] || die "could not compute the sha256 of the download"
if [ "$got" != "$want" ]; then
  die "checksum mismatch for sarban (expected $want, got $got); nothing was installed"
fi
say "Checksum OK ($got)"

# ── Install ────────────────────────────────────────────────────────────────

set -- install
[ -n "$BIN_DIR" ] && set -- "$@" --bin-dir "$BIN_DIR"
[ "$FORCE" = 1 ] && set -- "$@" --force
python3 "$TMP_DIR/sarban" "$@" || die "the install step failed"

# ── Setup needs bash 4 or newer; the dashboard does not ───────────────────

has_new_bash=0
for b in "$(command -v bash 2>/dev/null || true)" /opt/homebrew/bin/bash /usr/local/bin/bash; do
  [ -n "$b" ] && [ -x "$b" ] || continue
  if "$b" -c '[ "${BASH_VERSINFO[0]}" -ge 4 ]' 2>/dev/null; then
    has_new_bash=1
    break
  fi
done

say ""
say "Next:"
say "  cd into a repo, or an empty folder for a workspace of several repos"
say "  run: sarban"
say "  press Setup in the dashboard (or run: sarban setup)"
say "  run a chain file: claude-chain <file>, and watch it: chain-watch"
say "  (the same as sarban chain and sarban chain-watch)"
if [ "$has_new_bash" = 0 ]; then
  say ""
  say "Note: Setup needs bash 4 or newer, and none was found (macOS has 3.2)."
  say "  Install one with: brew install bash"
  say "  The dashboard itself works without it."
fi
