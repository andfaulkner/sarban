#!/usr/bin/env bash
# Post, update, or inspect a Jira comment through the REST API using an ADF file.
#
# This is the fallback for when the Atlassian MCP connector is not available.
# The MCP tool (addCommentToJiraIssue with contentFormat "adf") is preferred
# because it needs no shell credentials and is already permitted in this
# workspace, but both take the same ADF document produced by md-to-adf.py.
#
# Usage:
#   jira-post-comment.sh ISSUE-KEY comment.adf.json              # add
#   jira-post-comment.sh ISSUE-KEY comment.adf.json --update ID  # replace comment ID
#   jira-post-comment.sh ISSUE-KEY --show ID                     # print media nodes + rendered check
#   jira-post-comment.sh ISSUE-KEY --delete ID                   # remove a comment (only your own test posts)
#
# The ADF file may be the bare doc ({"type":"doc",...}) or already wrapped as
# {"body": {...}}. Prints the comment id and a focused link on success.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
# Jira site host: JIRA_DOMAIN from the environment or .env (e.g. your-org.atlassian.net)
if [[ -z "${JIRA_DOMAIN:-}" && -f "$ROOT_DIR/.env" ]]; then
  JIRA_DOMAIN="$(grep -E '^JIRA_DOMAIN=' "$ROOT_DIR/.env" | tail -1 | cut -d= -f2- | tr -d "\"'" || true)"
fi
JIRA_DOMAIN="${JIRA_DOMAIN:-}"; JIRA_DOMAIN="${JIRA_DOMAIN#https://}"; JIRA_DOMAIN="${JIRA_DOMAIN%/}"
JIRA_DOMAIN="${JIRA_DOMAIN:-your-org.atlassian.net}"
BASE="https://$JIRA_DOMAIN"

die() { echo "jira-post-comment: $*" >&2; exit 1; }
command -v curl >/dev/null || die "missing curl"; command -v python3 >/dev/null || die "missing python3"

if [[ -f "$ROOT_DIR/.env" ]]; then
  while IFS= read -r line || [[ -n "$line" ]]; do
    case "$line" in
      JIRA_EMAIL=*)     [[ -z "${JIRA_EMAIL:-}" ]]     && JIRA_EMAIL="${line#JIRA_EMAIL=}" ;;
      JIRA_API_TOKEN=*) [[ -z "${JIRA_API_TOKEN:-}" ]] && JIRA_API_TOKEN="${line#JIRA_API_TOKEN=}" ;;
    esac
  done < "$ROOT_DIR/.env"
fi
JIRA_EMAIL="${JIRA_EMAIL:-}"; JIRA_API_TOKEN="${JIRA_API_TOKEN:-}"
JIRA_EMAIL="${JIRA_EMAIL%\"}"; JIRA_EMAIL="${JIRA_EMAIL#\"}"
JIRA_API_TOKEN="${JIRA_API_TOKEN%\"}"; JIRA_API_TOKEN="${JIRA_API_TOKEN#\"}"
[[ -n "$JIRA_EMAIL" && -n "$JIRA_API_TOKEN" ]] || die "JIRA_EMAIL / JIRA_API_TOKEN not set in $ROOT_DIR/.env"

NETRC="$(mktemp)"; trap 'rm -f "$NETRC"' EXIT
printf 'machine %s login %s password %s\n' "$JIRA_DOMAIN" "$JIRA_EMAIL" "$JIRA_API_TOKEN" > "$NETRC"
jcurl() { curl -s --max-time 60 --netrc-file "$NETRC" -H "Content-Type: application/json" "$@"; }

ISSUE="${1:-}"; shift || true
[[ "$ISSUE" =~ ^[A-Z][A-Z0-9]+-[0-9]+$ ]] || die "first argument must be an issue key like PROJ-12345"

MODE="add"; ADF=""; CID=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --update) MODE="update"; CID="${2:-}"; shift 2 ;;
    --show)   MODE="show";   CID="${2:-}"; shift 2 ;;
    --delete) MODE="delete"; CID="${2:-}"; shift 2 ;;
    -h|--help) sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    -*) die "unknown flag: $1" ;;
    *) ADF="$1"; shift ;;
  esac
done

show_comment() {
  local tmp; tmp="$(mktemp)"
  jcurl "$BASE/rest/api/3/issue/$ISSUE/comment/$1?expand=renderedBody" > "$tmp"
  python3 - "$tmp" <<'PY'
import sys, json, re
d = json.load(open(sys.argv[1]))
if "errorMessages" in d:
    sys.exit("error: " + "; ".join(d["errorMessages"]))
media = []
def walk(n):
    if isinstance(n, dict):
        if n.get("type") in ("media", "mediaInline"):
            media.append(n["attrs"].get("id"))
        for v in n.values():
            walk(v)
    elif isinstance(n, list):
        for v in n:
            walk(v)
walk(d.get("body"))
rendered = d.get("renderedBody", "")
print(f"comment {d['id']} by {d['author']['displayName']} at {d['created'][:16]}")
print(f"media nodes: {len(media)}  rendered <img>: {rendered.count('<img')}")
text = re.sub(r"<[^>]+>", " ", rendered)
print("text:", re.sub(r"\s+", " ", text).strip()[:400])
PY
  local rc=$?; rm -f "$tmp"; return $rc
}

case "$MODE" in
  show)   [[ -n "$CID" ]] || die "--show needs a comment id"; show_comment "$CID"; exit 0 ;;
  delete)
    [[ -n "$CID" ]] || die "--delete needs a comment id"
    code="$(jcurl -o /dev/null -w '%{http_code}' -X DELETE "$BASE/rest/api/3/issue/$ISSUE/comment/$CID")"
    [[ "$code" == "204" ]] && { echo "deleted comment $CID"; exit 0; } || die "delete failed (HTTP $code)" ;;
esac

[[ -n "$ADF" && -f "$ADF" ]] || die "ADF file required (from md-to-adf.py)"
payload="$(python3 -c '
import sys, json
d = json.load(open(sys.argv[1]))
if d.get("type") == "doc":
    d = {"body": d}
if "body" not in d:
    sys.exit("ADF file must be a doc or {\"body\": doc}")
print(json.dumps(d))' "$ADF")"

if [[ "$MODE" == "update" ]]; then
  [[ -n "$CID" ]] || die "--update needs a comment id"
  resp="$(jcurl -w '\n%{http_code}' -X PUT "$BASE/rest/api/3/issue/$ISSUE/comment/$CID" --data-binary "$payload")"
else
  resp="$(jcurl -w '\n%{http_code}' -X POST "$BASE/rest/api/3/issue/$ISSUE/comment" --data-binary "$payload")"
fi
code="${resp##*$'\n'}"; body="${resp%$'\n'*}"
case "$code" in
  200|201) ;;
  *) echo "$body" | head -c 800 >&2; echo >&2
     if [[ "$body" == *ATTACHMENT_VALIDATION_ERROR* || "$body" == *"media"* ]]; then
       echo "hint: a media id was rejected. Re-run jira-attach.sh --reuse to refresh the map, or post without inline images and reference filenames instead." >&2
     fi
     die "post failed (HTTP $code)" ;;
esac
cid="$(printf '%s' "$body" | python3 -c 'import sys,json; print(json.load(sys.stdin)["id"])')"
echo "comment $cid: $BASE/browse/$ISSUE?focusedCommentId=$cid"
show_comment "$cid" >&2 || true
