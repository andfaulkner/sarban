#!/usr/bin/env bash
# gather-shareout-data.sh — Deterministically collect shareout source data.
#
# Gathers all commits authored by the CURRENT developer across every
# selected repo (all branches, merges excluded) plus all their PRs in the
# GitHub org, and writes both into a markdown doc that later chain steps
# (deck extraction, curation, proposals) append to.
#
# Identity is resolved at runtime — commits match `git config user.email`
# (or explicit --email flags) and PRs match the authenticated gh user
# (--author=@me). Nothing is hardcoded to a specific developer.
#
# Usage:
#   gather-shareout-data.sh --since YYYY-MM-DD [--out FILE]
#                           [--email ADDR]... [--owner ORG]
#
# Options:
#   --since YYYY-MM-DD  Start of the window (required — use the date of the
#                       last shareout)
#   --out FILE          Output doc (default:
#                       docs/investigations/payments-shareout-<YYYY-MM>-prep.md)
#   --email ADDR        Commit author email(s). Repeatable; any use replaces
#                       the git config user.email default (useful for
#                       secondary/noreply commit emails)
#   --owner ORG         GitHub org for the PR search (default: cloudbeds)
#
# The out-file is OVERWRITTEN. Paths are relative to the workspace root.
# Failures in `git fetch` or `gh search` are tolerated and recorded in the
# doc rather than aborting, so partial data is always better than none.

set -euo pipefail

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SELF_DIR/.." && pwd)"

SINCE=""
OUT="docs/investigations/payments-shareout-$(date +%Y-%m)-prep.md"
OWNER="cloudbeds"
EMAILS=()

usage() {
  sed -nE '2,/^$/s/^# ?//p' "$0"
  exit "${1:-0}"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --since) SINCE="$2"; shift 2 ;;
    --out)   OUT="$2"; shift 2 ;;
    --email) EMAILS+=("$2"); shift 2 ;;
    --owner) OWNER="$2"; shift 2 ;;
    -h|--help) usage 0 ;;
    *) echo "Unknown argument: $1" >&2; usage 1 ;;
  esac
done

if ! [[ "$SINCE" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]]; then
  echo "Error: --since is required and must be YYYY-MM-DD (got: ${SINCE:-<empty>})" >&2
  exit 1
fi

[[ "$OUT" != /* ]] && OUT="$REPO_ROOT/$OUT"
mkdir -p "$(dirname "$OUT")"

# Resolve the current developer's commit identity. Explicit --email flags
# replace the git config default entirely.
if [[ ${#EMAILS[@]} -eq 0 ]]; then
  default_email="$(git -C "$REPO_ROOT" config user.email || true)"
  if [[ -z "$default_email" ]]; then
    echo "Error: git user.email is not configured and no --email given" >&2
    exit 1
  fi
  EMAILS=("$default_email")
fi

EMAILS_DISPLAY="$(IFS=', '; echo "${EMAILS[*]}")"
echo "Author identity: commits by <$EMAILS_DISPLAY>; PRs by the authenticated gh user (@me)"

REPO_LIST="$REPO_ROOT/.claude/selected-repos.txt"
if [[ ! -f "$REPO_LIST" ]]; then
  echo "Error: $REPO_LIST not found — run ./cb setup" >&2
  exit 1
fi

TMP="$(mktemp -d "${TMPDIR:-/tmp}/shareout.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

# ─── Header ─────────────────────────────────────────────────────────────────

TODAY="$(date +%Y-%m-%d)"

{
  echo "# Payments Monthly Shareout Prep — activity since $SINCE"
  echo ""
  echo "Data window: **$SINCE → $TODAY**. Author under review: <$EMAILS_DISPLAY>" \
       "(commits) / the authenticated GitHub user (PRs)."
  echo "Commits and PRs below were collected mechanically by" \
       "\`scripts/gather-shareout-data.sh\`; later chain steps append the" \
       "deck-contents summary, the management shortlist, and the proposed" \
       "deck changes as further sections."
  echo ""
} > "$OUT"

# ─── Commits by repo ────────────────────────────────────────────────────────

echo "## Commits by repo" >> "$OUT"
echo "" >> "$OUT"

# name<TAB>path rows: the workspace repo itself, then every selected repo.
repo_rows="$TMP/repos.tsv"
printf 'ai-workspace\t%s\n' "$REPO_ROOT" > "$repo_rows"
while IFS= read -r name; do
  [[ -z "$name" ]] && continue
  printf '%s\t%s/repos/%s\n' "$name" "$REPO_ROOT" "$name" >> "$repo_rows"
done < "$REPO_LIST"

total_commits=0
repos_with_commits=0
zero_repos=""
fetch_failures=""
missing_repos=""

while IFS=$'\t' read -r name path; do
  if [[ ! -d "$path/.git" && ! -f "$path/.git" ]]; then
    missing_repos="${missing_repos:+$missing_repos, }$name"
    continue
  fi

  if ! git -C "$path" fetch --all --quiet 2>/dev/null; then
    fetch_failures="${fetch_failures:+$fetch_failures, }$name"
  fi

  author_args=()
  for e in "${EMAILS[@]}"; do author_args+=(--author="$e"); done

  commits="$(git -C "$path" log --all --no-merges "${author_args[@]}" \
      --since="$SINCE" --date=short --pretty='%h %ad %s' 2>/dev/null \
      | awk '!seen[$1]++' || true)"

  if [[ -z "$commits" ]]; then
    zero_repos="${zero_repos:+$zero_repos, }$name"
    continue
  fi

  count="$(printf '%s\n' "$commits" | wc -l | tr -d ' ')"
  total_commits=$((total_commits + count))
  repos_with_commits=$((repos_with_commits + 1))

  {
    echo "### $name ($count commits)"
    echo ""
    echo '```'
    printf '%s\n' "$commits"
    echo '```'
    echo ""
  } >> "$OUT"
done < "$repo_rows"

{
  [[ -n "$zero_repos" ]] && echo "Repos checked with zero commits in the window: $zero_repos"
  [[ -n "$missing_repos" ]] && echo "" && echo "Repos in the selection list but missing on disk (skipped): $missing_repos"
  [[ -n "$fetch_failures" ]] && echo "" && echo "Repos where \`git fetch\` failed (local data only, may be stale): $fetch_failures"
  echo ""
} >> "$OUT"

# ─── Pull requests ──────────────────────────────────────────────────────────

echo "## Pull requests" >> "$OUT"
echo "" >> "$OUT"

total_prs=0
pr_note=""

if ! command -v gh >/dev/null 2>&1; then
  pr_note="gh CLI not available — PR data could not be collected."
else
  JSON_FIELDS="url,repository,number,title,state,createdAt,closedAt"
  created_json="$TMP/created.json"
  merged_json="$TMP/merged.json"

  if ! gh search prs --author=@me --owner="$OWNER" \
        --created=">=$SINCE" --limit 200 --json "$JSON_FIELDS" \
        > "$created_json" 2>"$TMP/created.err"; then
    echo '[]' > "$created_json"
    pr_note="gh search (created>=$SINCE) failed: $(head -c 300 "$TMP/created.err")"
  fi
  if ! gh search prs --author=@me --owner="$OWNER" \
        --merged-at=">=$SINCE" --limit 200 --json "$JSON_FIELDS" \
        > "$merged_json" 2>"$TMP/merged.err"; then
    echo '[]' > "$merged_json"
    pr_note="${pr_note:+$pr_note }gh search (merged-at>=$SINCE) failed: $(head -c 300 "$TMP/merged.err")"
  fi

  # Union both searches, dedupe by URL, tag anything from the merged-at
  # search as merged (gh's `state` field only distinguishes open/closed).
  jq -s '
    (.[1] | map(.url)) as $merged_urls |
    (add | unique_by(.url))
    | map(. + {merged: (.url as $u | ($merged_urls | index($u)) != null)})
    | sort_by(.repository.nameWithOwner, .createdAt)
  ' "$created_json" "$merged_json" > "$TMP/prs.json"

  total_prs="$(jq 'length' "$TMP/prs.json")"

  if [[ "$total_prs" -gt 0 ]]; then
    jq -r '
      group_by(.repository.nameWithOwner)[]
      | "### " + .[0].repository.nameWithOwner + "\n\n"
        + (map(
            "- " + .title + " (#" + (.number|tostring) + ") — "
            + (if .merged then "merged" else .state end)
            + ", created " + .createdAt[0:10]
            + (if .merged and .closedAt != null then ", merged " + .closedAt[0:10] else "" end)
            + "\n  " + .url
          ) | join("\n"))
        + "\n"
    ' "$TMP/prs.json" >> "$OUT"
  fi

  for f in created merged; do
    if [[ "$(jq 'length' "$TMP/$f.json")" -eq 200 ]]; then
      pr_note="${pr_note:+$pr_note }The $f search hit the 200-result cap — results may be truncated."
    fi
  done
fi

if [[ "$total_prs" -eq 0 && -z "$pr_note" ]]; then
  pr_note="No PRs found in the window."
fi
[[ -n "$pr_note" ]] && { echo "$pr_note" >> "$OUT"; echo "" >> "$OUT"; }

# ─── Summary ────────────────────────────────────────────────────────────────

echo "Wrote: $OUT"
echo "Commits: $total_commits across $repos_with_commits repos"
echo "PRs: $total_prs"
[[ -n "$fetch_failures" ]] && echo "Fetch failures: $fetch_failures"
[[ -n "$missing_repos" ]] && echo "Missing repos: $missing_repos"
[[ -n "$pr_note" ]] && echo "PR note: $pr_note"
exit 0
