#!/usr/bin/env bash
# =============================================================================
# graft-index.sh — selection-driven graft index builder and status checker
#
# Computes the graft --only-dir whitelist from .claude/selected-repos.txt (plus
# per-repo subtree overrides in scripts/graft/only-dirs.conf) and drives graft
# with it, so the code graph tracks whatever repos the developer has selected
# instead of drifting out of sync.
#
# Usage:
#   ./scripts/graft-index.sh build    Build the graph over the current selection
#   ./scripts/graft-index.sh dirs     Print the computed --only-dir list
#   ./scripts/graft-index.sh status   Compare the built index against the selection
#   ./scripts/graft-index.sh check    Run `npx graft check` (pass-through exit code)
#   ./scripts/graft-index.sh nodes    Regenerate the cross-repo bridge nodes alone
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE="$(dirname "$SCRIPT_DIR")"
CLAUDE_DIR="$WORKSPACE/.claude"
REPOS_DIR="$WORKSPACE/repos"
SELECTED_REPOS_FILE="$CLAUDE_DIR/selected-repos.txt"
ONLY_DIRS_CONF="$SCRIPT_DIR/graft/only-dirs.conf"
BRIDGE_NODES_SCRIPT="$SCRIPT_DIR/graft/generate-bridge-nodes.mjs"
FINGERPRINT_GLOB="$WORKSPACE/graft/.cache/fingerprint.*.json"

source "$SCRIPT_DIR/_load-repo-paths.sh" "$WORKSPACE"

# ─── Colors ──────────────────────────────────────────────────────────────────

if [[ -t 1 ]]; then
  BOLD=$'\033[1m' DIM=$'\033[2m' GREEN=$'\033[32m' YELLOW=$'\033[33m'
  CYAN=$'\033[36m' RED=$'\033[31m' RESET=$'\033[0m'
else
  BOLD='' DIM='' GREEN='' YELLOW='' CYAN='' RED='' RESET=''
fi

info()  { echo -e "${CYAN}▸${RESET} $*"; }
ok()    { echo -e "${GREEN}✔${RESET} $*"; }
warn()  { echo -e "${YELLOW}▸${RESET} $*" >&2; }
die()   { echo -e "${RED}✘${RESET} $*" >&2; exit 1; }

# ─── Only-dir computation ────────────────────────────────────────────────────

# Look up scripts/graft/only-dirs.conf's subdir override for repo $1.
# Prints the space-separated subdir list to stdout, or nothing if there's no
# row for this repo (or no conf file at all) — meaning "index the whole repo".
lookup_subdirs() {
  local name="$1"
  [[ -f "$ONLY_DIRS_CONF" ]] || return 0
  awk -F'\t' -v n="$name" '
    /^[[:space:]]*#/ { next }
    /^[[:space:]]*$/ { next }
    $1 == n { print $2; exit }
  ' "$ONLY_DIRS_CONF"
}

# Appends $1 (a workspace-relative path) to the ONLY_DIRS_ACC accumulator if it
# exists on disk, otherwise warns and skips it.
_add_only_dir() {
  local rel="$1"
  if [[ -e "$WORKSPACE/$rel" ]]; then
    ONLY_DIRS_ACC+=("$rel")
  else
    warn "missing on disk, skipping: $rel"
  fi
}

declare -a ONLY_DIRS_ACC=()

# Computes the sorted --only-dir whitelist for the current repo selection.
# Writes the list to stdout, one path per line. Writes diagnostics (missing
# paths, repos that live outside repos/ and can't be indexed) to stderr.
compute_only_dirs() {
  [[ -f "$SELECTED_REPOS_FILE" ]] || die "No selected-repos.txt — run ./cb setup first."

  ONLY_DIRS_ACC=()

  local base
  for base in scripts tests cb; do
    _add_only_dir "$base"
  done

  local repo
  while IFS= read -r repo; do
    [[ -z "$repo" ]] && continue

    local abs_path="${DIR_PATH[$repo]:-$REPOS_DIR/$repo}"
    if [[ "$abs_path" != "$REPOS_DIR"/* ]]; then
      warn "not indexable (outside repos/): $repo -> $abs_path"
      continue
    fi

    local subdirs
    subdirs="$(lookup_subdirs "$repo")"
    if [[ -z "$subdirs" ]]; then
      _add_only_dir "repos/$repo"
    else
      local sub
      for sub in $subdirs; do
        _add_only_dir "repos/$repo/$sub"
      done
    fi
  done < <(grep -v '^[[:space:]]*$' "$SELECTED_REPOS_FILE")

  printf '%s\n' "${ONLY_DIRS_ACC[@]}" | sort -u
}

# ─── Commands ────────────────────────────────────────────────────────────────

cmd_dirs() {
  compute_only_dirs
}

cmd_build() {
  local -a only_dirs=()
  while IFS= read -r d; do
    only_dirs+=("$d")
  done < <(compute_only_dirs)

  [[ ${#only_dirs[@]} -gt 0 ]] || die "No indexable paths computed — check selected-repos.txt"

  local -a graft_args=(build --follow-nested-repos)
  local d
  for d in "${only_dirs[@]}"; do
    graft_args+=(--only-dir "$d")
  done

  info "Building graft index over ${#only_dirs[@]} paths..."

  local log
  log="$(mktemp)"
  local start end elapsed
  start=$(date +%s)
  (
    cd "$WORKSPACE"
    GRAFT_NO_GITIGNORE=1 GRAFT_NO_IGNORE=1 npx graft "${graft_args[@]}"
  ) 2>&1 | tee "$log"
  end=$(date +%s)
  elapsed=$((end - start))

  if [[ -f "$BRIDGE_NODES_SCRIPT" ]]; then
    info "Generating cross-repo bridge nodes..."
    node "$BRIDGE_NODES_SCRIPT"
  fi

  local wiring_line
  wiring_line="$(grep '✓ wiring:' "$log" | tail -1 || true)"
  rm -f "$log"

  echo ""
  ok "Build complete in ${elapsed}s"
  [[ -n "$wiring_line" ]] && echo "$wiring_line"
}

cmd_status() {
  local fp
  fp="$(ls -t $FINGERPRINT_GLOB 2>/dev/null | head -1 || true)"

  if [[ -z "$fp" ]]; then
    echo "graft: no index yet"
    return 2
  fi

  command -v jq &>/dev/null || die "jq not found — required to read $fp"

  local -a indexed=()
  while IFS= read -r d; do
    [[ -n "$d" ]] && indexed+=("$d")
  done < <(jq -r '.onlyDirs[]? // empty' "$fp" | sort -u)

  local -a current=()
  while IFS= read -r d; do
    current+=("$d")
  done < <(compute_only_dirs)

  local -a added=() removed=()
  local d
  for d in "${current[@]}"; do
    printf '%s\n' "${indexed[@]:-}" | grep -qxF "$d" || added+=("$d")
  done
  for d in "${indexed[@]}"; do
    printf '%s\n' "${current[@]:-}" | grep -qxF "$d" || removed+=("$d")
  done

  if [[ ${#added[@]} -eq 0 && ${#removed[@]} -eq 0 ]]; then
    ok "graft: in sync (${#current[@]} paths)"
    return 0
  fi

  for d in "${added[@]}"; do echo "+ $d"; done
  for d in "${removed[@]}"; do echo "- $d"; done
  return 1
}

cmd_check() {
  cd "$WORKSPACE"
  npx graft check
}

cmd_nodes() {
  [[ -f "$BRIDGE_NODES_SCRIPT" ]] || die "Bridge node generator not found: $BRIDGE_NODES_SCRIPT"
  node "$BRIDGE_NODES_SCRIPT"
}

cmd_help() {
  cat <<EOF
Usage: ./cb graft <command>

Build or check the graft code graph over the selected repos.

Commands:
  build    Compute the selection's --only-dir list and run npx graft build
  dirs     Print the computed --only-dir list, one per line
  status   Compare the built index against the current selection
  check    Run npx graft check (pass-through exit code)
  nodes    Regenerate the cross-repo bridge nodes (graft/xrepo-*.md) alone
  -h       Show this help
EOF
}

# ─── Main ────────────────────────────────────────────────────────────────────

main() {
  local cmd="${1:-help}"
  shift || true

  case "$cmd" in
    build)          cmd_build "$@" ;;
    dirs)           cmd_dirs "$@" ;;
    status)         cmd_status "$@" ;;
    check)          cmd_check "$@" ;;
    nodes)          cmd_nodes "$@" ;;
    -h|--help|help) cmd_help ;;
    *)
      echo -e "${RED}Unknown command: $cmd${RESET}" >&2
      cmd_help >&2
      exit 1
      ;;
  esac
}

main "$@"
