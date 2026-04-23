#!/usr/bin/env bash
# List the current user's open PRs across GitHub, grouped by status, sorted by most recently updated.
# Requires: gh CLI authenticated (`gh auth login`).
set -euo pipefail

MODE="all"
for arg in "$@"; do
  case "$arg" in
    --drafts-only) MODE="drafts" ;;
    --no-drafts)   MODE="ready" ;;
    -h|--help)
      echo "Usage: $(basename "$0") [--drafts-only|--no-drafts]"
      exit 0
      ;;
  esac
done

if ! command -v gh >/dev/null 2>&1; then
  echo "Error: gh CLI is not installed. Install from https://cli.github.com/" >&2
  exit 1
fi

if ! command -v jq >/dev/null 2>&1; then
  echo "Error: jq is not installed." >&2
  exit 1
fi

# Terminal hyperlink support (OSC 8)
if [[ -t 1 ]]; then
  link() { printf '\e]8;;%s\e\\\e[4;36m%s\e[0m\e]8;;\e\\' "$1" "$2"; }
else
  link() { printf '[%s](%s)' "$2" "$1"; }
fi

# gh search prs understands @me as the authenticated user
RESPONSE=$(gh search prs \
  --author=@me \
  --state=open \
  --limit 100 \
  --sort updated \
  --order desc \
  --json number,title,url,repository,isDraft,createdAt,updatedAt 2>&1) || {
    echo "Error: failed to query GitHub." >&2
    echo "$RESPONSE" >&2
    echo "" >&2
    echo "Try: gh auth login" >&2
    exit 1
  }

TOTAL=$(echo "$RESPONSE" | jq 'length')

if [[ "$TOTAL" == "0" ]]; then
  echo "**No open pull requests.**"
  exit 0
fi

# Apply filter mode and count filtered results
FILTERED=$(echo "$RESPONSE" | jq --arg mode "$MODE" '
  map(select(
    ($mode == "all") or
    ($mode == "drafts" and .isDraft) or
    ($mode == "ready"  and (.isDraft | not))
  ))
')

FILTERED_COUNT=$(echo "$FILTERED" | jq 'length')

case "$MODE" in
  drafts) HEADER="**${FILTERED_COUNT} open draft PR(s)**" ;;
  ready)  HEADER="**${FILTERED_COUNT} open PR(s) ready for review**" ;;
  *)      HEADER="**${FILTERED_COUNT} open PR(s)**" ;;
esac

echo "$HEADER"
echo ""

if [[ "$FILTERED_COUNT" == "0" ]]; then
  exit 0
fi

# Emit tab-separated rows: draft_flag(0=ready,1=draft), repo, number, url, title, updatedAt
ROWS=$(echo "$FILTERED" | jq -r '.[] | [
  (if .isDraft then 1 else 0 end),
  .repository.nameWithOwner,
  .number,
  .url,
  .title,
  .updatedAt
] | @tsv')

print_group() {
  local label="$1"
  local flag="$2"
  local group
  group=$(echo "$ROWS" | awk -F'\t' -v f="$flag" '$1 == f')
  [[ -z "$group" ]] && return

  local count
  count=$(echo "$group" | wc -l | tr -d ' ')
  echo ""
  echo "### ${label} (${count})"
  echo ""

  # Sort the group by updatedAt descending (column 6)
  echo "$group" | sort -t$'\t' -k6,6r | while IFS=$'\t' read -r _ repo number url title _; do
    linked=$(link "$url" "${repo}#${number}")
    printf -- '- %s — %s\n' "$linked" "$title"
  done
}

case "$MODE" in
  drafts) print_group "Drafts" 1 ;;
  ready)  print_group "Ready for review" 0 ;;
  *)
    print_group "Ready for review" 0
    print_group "Drafts" 1
    ;;
esac
