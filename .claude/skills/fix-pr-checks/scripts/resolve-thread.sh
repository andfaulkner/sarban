#!/usr/bin/env bash
set -euo pipefail

# resolve-thread.sh - Reply to a PR review thread (optional) and mark it resolved.
#
# Usage:
#   resolve-thread.sh <owner/repo> <pr-number> <thread-id> [--reply "text"] \
#       [--comment-id N] [--no-resolve] [--dry-run]
#
#   thread-id    GraphQL review thread node id (PRRT_...) from fetch-pr-comments.sh
#   --reply      Post this text as a reply before resolving. Needs --comment-id.
#   --comment-id REST id of the thread's first comment (first_comment_id in the
#                fetch output). Required with --reply.
#   --no-resolve Only post the reply; leave the thread open.
#   --dry-run    Print what would be sent, do nothing.
#
# Outputs JSON: { thread_id, replied, resolved, is_resolved, reply_url }
#
# Only call this for a thread whose request has actually been addressed in the
# pushed code, or whose request is already satisfied. Resolving unaddressed
# feedback hides it from reviewers.

usage() {
  echo "Usage: resolve-thread.sh <owner/repo> <pr-number> <thread-id> [--reply \"text\"] [--comment-id N] [--no-resolve] [--dry-run]" >&2
  exit 2
}

REPO="${1:-}"; PR_NUMBER="${2:-}"; THREAD_ID="${3:-}"
[[ -z "$REPO" || -z "$PR_NUMBER" || -z "$THREAD_ID" ]] && usage
shift 3

REPLY=""
COMMENT_ID=""
DO_RESOLVE=true
DRY_RUN=false
while [[ $# -gt 0 ]]; do
  case "$1" in
    --reply)      REPLY="${2:-}"; shift 2 ;;
    --comment-id) COMMENT_ID="${2:-}"; shift 2 ;;
    --no-resolve) DO_RESOLVE=false; shift ;;
    --dry-run)    DRY_RUN=true; shift ;;
    *) echo "Unknown option: $1" >&2; usage ;;
  esac
done

if [[ -n "$REPLY" && -z "$COMMENT_ID" ]]; then
  echo "--reply requires --comment-id (the thread's first_comment_id)" >&2
  exit 2
fi
if [[ "$THREAD_ID" != PRRT_* ]]; then
  echo "thread-id should be a review thread node id (PRRT_...), got: $THREAD_ID" >&2
  exit 2
fi

replied=false
reply_url=""
resolved=false
is_resolved=null

if [[ -n "$REPLY" ]]; then
  if $DRY_RUN; then
    echo "[dry-run] POST repos/$REPO/pulls/$PR_NUMBER/comments/$COMMENT_ID/replies" >&2
    echo "[dry-run] body: $REPLY" >&2
  else
    resp=$(gh api -X POST "repos/$REPO/pulls/$PR_NUMBER/comments/$COMMENT_ID/replies" -f body="$REPLY" 2>&1) || {
      echo "Reply failed: $resp" >&2
      exit 1
    }
    replied=true
    reply_url=$(echo "$resp" | jq -r '.html_url // ""')
  fi
fi

if $DO_RESOLVE; then
  MUTATION='mutation($id:ID!){ resolveReviewThread(input:{threadId:$id}){ thread{ id isResolved } } }'
  if $DRY_RUN; then
    echo "[dry-run] graphql resolveReviewThread threadId=$THREAD_ID" >&2
  else
    resp=$(gh api graphql -f query="$MUTATION" -f id="$THREAD_ID" 2>&1) || {
      echo "Resolve failed: $resp" >&2
      exit 1
    }
    is_resolved=$(echo "$resp" | jq '.data.resolveReviewThread.thread.isResolved')
    if [[ "$is_resolved" == "true" ]]; then
      resolved=true
    else
      echo "Resolve returned isResolved=$is_resolved for $THREAD_ID" >&2
      exit 1
    fi
  fi
fi

jq -n \
  --arg thread_id "$THREAD_ID" \
  --argjson replied "$replied" \
  --argjson resolved "$resolved" \
  --argjson is_resolved "$is_resolved" \
  --arg reply_url "$reply_url" \
  --argjson dry_run "$DRY_RUN" \
  '{thread_id: $thread_id, replied: $replied, resolved: $resolved, is_resolved: $is_resolved, reply_url: $reply_url, dry_run: $dry_run}'
