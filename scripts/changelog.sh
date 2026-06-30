#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
CHANGELOG="$REPO_ROOT/CHANGELOG.md"

get_latest_semver_tag() {
  git -C "$REPO_ROOT" tag --list 'v*' --sort=-v:refname 2>/dev/null | head -1
}

get_version() {
  node -p "require('$REPO_ROOT/package.json').version"
}

generate_section() {
  local version="$1" from_ref="$2" to_ref="${3:-HEAD}" release_date

  if [[ "$to_ref" == "HEAD" ]]; then
    release_date=$(date +%Y-%m-%d)
  else
    release_date=$(git -C "$REPO_ROOT" log -1 --format='%ai' "$to_ref" | cut -d' ' -f1)
  fi

  local -a features=() fixes=() improvements=() other=()

  local -a log_args=("--no-merges" "--format=%s")
  if [[ -n "$from_ref" ]]; then
    log_args=("${from_ref}..${to_ref}" "${log_args[@]}")
  else
    log_args=("$to_ref" "${log_args[@]}")
  fi

  local re_scoped='^([a-zA-Z]+)\(([^)]+)\):[[:space:]]+(.+)$'
  local re_plain='^([a-zA-Z]+):[[:space:]]+(.+)$'

  while IFS= read -r msg; do
    [[ -z "$msg" ]] && continue

    local type desc

    if [[ "$msg" =~ $re_scoped ]]; then
      type="${BASH_REMATCH[1]}"
      desc="**${BASH_REMATCH[2]}**: ${BASH_REMATCH[3]}"
    elif [[ "$msg" =~ $re_plain ]]; then
      type="${BASH_REMATCH[1]}"
      desc="${BASH_REMATCH[2]}"
    else
      type="other"
      desc="$msg"
    fi

    case "$type" in
      feat)          features+=("$desc") ;;
      fix)           fixes+=("$desc") ;;
      refactor|perf) improvements+=("$desc") ;;
      *)             other+=("$desc") ;;
    esac
  done < <(git -C "$REPO_ROOT" log "${log_args[@]}" | awk '!seen[$0]++')

  printf '## v%s — %s\n\n' "$version" "$release_date"

  if [[ ${#features[@]} -gt 0 ]]; then
    printf '### Features\n'
    for item in "${features[@]}"; do printf -- '- %s\n' "$item"; done
    printf '\n'
  fi

  if [[ ${#fixes[@]} -gt 0 ]]; then
    printf '### Fixes\n'
    for item in "${fixes[@]}"; do printf -- '- %s\n' "$item"; done
    printf '\n'
  fi

  if [[ ${#improvements[@]} -gt 0 ]]; then
    printf '### Improvements\n'
    for item in "${improvements[@]}"; do printf -- '- %s\n' "$item"; done
    printf '\n'
  fi

  if [[ ${#other[@]} -gt 0 ]]; then
    printf '### Other\n'
    for item in "${other[@]}"; do printf -- '- %s\n' "$item"; done
    printf '\n'
  fi
}

prepend_to_changelog() {
  local section="$1"

  if [[ -f "$CHANGELOG" ]]; then
    local tmp
    tmp=$(mktemp)
    {
      head -1 "$CHANGELOG"
      printf '\n%s\n' "$section"
      awk 'NR==1{next} NR==2 && /^$/{next} {print}' "$CHANGELOG"
    } > "$tmp"
    mv "$tmp" "$CHANGELOG"
  else
    {
      printf '# Changelog\n\n'
      printf '%s\n' "$section"
    } > "$CHANGELOG"
  fi
}

# ─── Commands ───────────────────────────────────────────────────────────────

case "${1:-}" in
  --check)
    latest=$(get_latest_semver_tag)
    if [[ -z "$latest" ]]; then
      exit 0
    fi
    count=$(git -C "$REPO_ROOT" rev-list "$latest..HEAD" --no-merges --count)
    if [[ "$count" -eq 0 ]]; then
      echo "No commits since ${latest}. Nothing to release." >&2
      exit 1
    fi
    ;;

  --dry-run)
    latest=$(get_latest_semver_tag)
    version=$(get_version)
    printf '\n'
    generate_section "$version" "$latest"
    ;;

  --backfill)
    target="${2:?Usage: changelog.sh --backfill <tag>}"
    prev=""
    found=false
    while IFS= read -r tag; do
      if [[ "$found" == true ]]; then
        prev="$tag"
        break
      fi
      if [[ "$tag" == "$target" ]]; then
        found=true
      fi
    done < <(git -C "$REPO_ROOT" tag --sort=-creatordate)

    version="${target#v}"
    section=$(generate_section "$version" "$prev" "$target")
    prepend_to_changelog "$section"
    echo "Backfilled ${target} section into CHANGELOG.md"
    ;;

  "")
    latest=$(get_latest_semver_tag)
    version=$(get_version)
    section=$(generate_section "$version" "$latest")
    prepend_to_changelog "$section"
    ;;

  *)
    echo "Usage: changelog.sh [--check | --dry-run | --backfill <tag>]" >&2
    exit 1
    ;;
esac
