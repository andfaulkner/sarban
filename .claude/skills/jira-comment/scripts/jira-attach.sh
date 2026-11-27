#!/usr/bin/env bash
# Upload files as attachments to a Jira issue and resolve each one's media UUID.
#
# The numeric attachment id that the REST API returns is NOT what an ADF
# comment needs to show an image inline. Inline images need the media-services
# UUID, which Jira only exposes indirectly: GET /rest/api/3/attachment/content/{id}
# answers with a 303 whose Location header is
# https://api.media.atlassian.com/file/<UUID>/binary?... . This script uploads,
# follows that trick for every file, and prints the mapping so md-to-adf.py can
# turn ![alt](filename.png) lines into inline media nodes.
#
# Usage:
#   jira-attach.sh ISSUE-KEY file[:name-on-jira.png] ... [--reuse] [--dry-run]
#
#   file:name     upload `file` but call it `name` on Jira (descriptive names
#                 read better in the gallery and are what comments reference)
#   --reuse       if an attachment with the same filename already exists on the
#                 issue, reference it instead of uploading a duplicate
#   --max-width N downscale images wider than N px before upload (macOS sips).
#                 Retina screenshots are 2500+ px wide and render huge inline;
#                 1600 is a good default for UI evidence
#   --dry-run     check auth, issue, and files; upload nothing
#
# Output: JSON array on stdout, one object per file:
#   {"id","filename","mediaId","mimeType","size","reused"}
# The same entries are merged into tmp/jira-comment/<ISSUE>-attachments.json
# under the workspace root (existing entries with the same filename are replaced).
#
# Credentials: JIRA_EMAIL and JIRA_API_TOKEN from the workspace .env (or the
# environment). Nothing secret is ever put on a command line, so this runs
# inside the default sandbox without tripping the permission classifier.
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

die() { echo "jira-attach: $*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "missing dependency: $1"; }
need curl; need python3

# --- load credentials (parse .env line by line; never `source` it) ----------
if [[ -f "$ROOT_DIR/.env" ]]; then
  while IFS= read -r line || [[ -n "$line" ]]; do
    case "$line" in
      JIRA_EMAIL=*)     [[ -z "${JIRA_EMAIL:-}" ]]     && JIRA_EMAIL="${line#JIRA_EMAIL=}" ;;
      JIRA_API_TOKEN=*) [[ -z "${JIRA_API_TOKEN:-}" ]] && JIRA_API_TOKEN="${line#JIRA_API_TOKEN=}" ;;
    esac
  done < "$ROOT_DIR/.env"
fi
JIRA_EMAIL="${JIRA_EMAIL:-}"; JIRA_API_TOKEN="${JIRA_API_TOKEN:-}"
# strip optional surrounding quotes
JIRA_EMAIL="${JIRA_EMAIL%\"}"; JIRA_EMAIL="${JIRA_EMAIL#\"}"
JIRA_API_TOKEN="${JIRA_API_TOKEN%\"}"; JIRA_API_TOKEN="${JIRA_API_TOKEN#\"}"
[[ -n "$JIRA_EMAIL" && -n "$JIRA_API_TOKEN" ]] || die "JIRA_EMAIL / JIRA_API_TOKEN not set. Add them to $ROOT_DIR/.env (token: https://id.atlassian.com/manage-profile/security/api-tokens)"

# Keep credentials out of argv: curl reads them from a config file.
NETRC="$(mktemp)"; trap 'rm -f "$NETRC"' EXIT
printf 'machine %s login %s password %s\n' "$JIRA_DOMAIN" "$JIRA_EMAIL" "$JIRA_API_TOKEN" > "$NETRC"
jcurl() { curl -s --max-time 60 --netrc-file "$NETRC" "$@"; }

# --- args -------------------------------------------------------------------
ISSUE=""; REUSE=0; DRY=0; MAXW=""; FILES=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --reuse) REUSE=1 ;;
    --dry-run) DRY=1 ;;
    --max-width) MAXW="${2:-}"; shift; [[ "$MAXW" =~ ^[0-9]+$ ]] || die "--max-width needs a number" ;;
    --max-width=*) MAXW="${1#*=}"; [[ "$MAXW" =~ ^[0-9]+$ ]] || die "--max-width needs a number" ;;
    -h|--help) sed -n '2,33p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    -*) die "unknown flag: $1" ;;
    *) if [[ -z "$ISSUE" ]]; then ISSUE="$1"; else FILES+=("$1"); fi ;;
  esac
  shift
done
[[ -n "$MAXW" ]] && ! command -v sips >/dev/null 2>&1 && die "--max-width needs sips (macOS). Resize the images yourself and drop the flag."
RESIZE_DIR=""
[[ "$ISSUE" =~ ^[A-Z][A-Z0-9]+-[0-9]+$ ]] || die "first argument must be an issue key like PROJ-12345 (got '${ISSUE:-}')"
[[ ${#FILES[@]} -gt 0 ]] || die "no files given"

# --- preflight: auth, issue, files -----------------------------------------
who="$(jcurl -w '\n%{http_code}' "$BASE/rest/api/3/myself")"
code="${who##*$'\n'}"
[[ "$code" == "200" ]] || die "auth check failed (HTTP $code). Token expired? Regenerate at id.atlassian.com > API tokens and update .env"

existing_json="$(jcurl -w '\n%{http_code}' "$BASE/rest/api/3/issue/$ISSUE?fields=attachment")"
code="${existing_json##*$'\n'}"; existing_json="${existing_json%$'\n'*}"
[[ "$code" == "200" ]] || die "cannot read $ISSUE (HTTP $code). Check the key and that you have access"

# filename<TAB>id<TAB>mimeType<TAB>size of what is already on the issue
existing_tsv="$(printf '%s' "$existing_json" | python3 -c '
import sys, json
for a in json.load(sys.stdin)["fields"]["attachment"]:
    print("\t".join([a["filename"], a["id"], str(a.get("mimeType") or ""), str(a.get("size") or "")]))')"

declare -a SRC NAME
for spec in "${FILES[@]}"; do
  src="${spec%%:*}"; name="${spec#*:}"
  [[ "$spec" == *:* ]] || name="$(basename "$src")"
  src="${src/#\~/$HOME}"
  [[ -f "$src" && -r "$src" ]] || die "file not found or unreadable: $src"
  [[ "$name" =~ ^[A-Za-z0-9._-]+$ ]] || die "name '$name' should be letters, digits, dot, dash, underscore only (spaces break inline references)"
  if [[ -n "$MAXW" && "$src" =~ \.(png|jpe?g|PNG|JPE?G)$ ]]; then
    w="$(sips -g pixelWidth "$src" 2>/dev/null | awk '/pixelWidth/ {print $2}')"
    if [[ "${w:-0}" -gt "$MAXW" ]]; then
      [[ -n "$RESIZE_DIR" ]] || { RESIZE_DIR="$(mktemp -d)"; trap 'rm -f "$NETRC"; rm -rf "$RESIZE_DIR"' EXIT; }
      resized="$RESIZE_DIR/$name"
      sips --resampleWidth "$MAXW" "$src" --out "$resized" >/dev/null 2>&1 || die "sips failed to resize $src"
      echo "resized: $name ${w}px -> ${MAXW}px" >&2
      src="$resized"
    fi
  fi
  SRC+=("$src"); NAME+=("$name")
done

resolve_media_id() {  # $1 = attachment id -> UUID on stdout
  jcurl -o /dev/null -D - "$BASE/rest/api/3/attachment/content/$1" \
    | tr -d '\r' | awk 'tolower($1)=="location:" {print $2}' \
    | sed -E 's#.*/file/([0-9a-f-]{36})/.*#\1#' | head -1
}

results=()
for i in "${!SRC[@]}"; do
  src="${SRC[$i]}"; name="${NAME[$i]}"
  dup_row="$(printf '%s\n' "$existing_tsv" | awk -F'\t' -v n="$name" '$1==n {print; exit}')"
  dup_id="$(printf '%s' "$dup_row" | cut -f2)"

  if [[ "$DRY" == 1 ]]; then
    echo "would upload: $src -> $name${dup_id:+  (already on issue as id $dup_id)}" >&2
    continue
  fi

  if [[ -n "$dup_id" && "$REUSE" == 1 ]]; then
    media="$(resolve_media_id "$dup_id")"
    [[ -n "$media" ]] || die "could not resolve media id for existing attachment $dup_id ($name)"
    results+=("$(printf '%s' "$dup_row" | python3 -c '
import sys, json
f, i, mt, sz = sys.stdin.read().rstrip("\n").split("\t")
print(json.dumps({"id": i, "filename": f, "mediaId": sys.argv[1], "mimeType": mt or None, "size": int(sz) if sz else None, "reused": True}))' "$media")")
    echo "reused: $name (id $dup_id, media $media)" >&2
    continue
  fi
  [[ -n "$dup_id" ]] && echo "warning: $ISSUE already has an attachment named $name (id $dup_id); uploading another copy. Use --reuse to reference the existing one instead." >&2

  resp="$(jcurl -w '\n%{http_code}' -X POST "$BASE/rest/api/3/issue/$ISSUE/attachments" \
      -H "X-Atlassian-Token: no-check" -F "file=@$src;filename=$name")"
  code="${resp##*$'\n'}"; body="${resp%$'\n'*}"
  [[ "$code" == "200" ]] || die "upload failed for $name (HTTP $code): ${body:0:400}"

  entry="$(printf '%s' "$body" | python3 -c '
import sys, json
a = json.load(sys.stdin)[0]
print(json.dumps({"id": a["id"], "filename": a["filename"], "mimeType": a.get("mimeType"), "size": a.get("size")}))')"
  att_id="$(printf '%s' "$entry" | python3 -c 'import sys,json; print(json.load(sys.stdin)["id"])')"
  media="$(resolve_media_id "$att_id")"
  [[ -n "$media" ]] || die "uploaded $name (id $att_id) but could not resolve its media id; inline embedding will not work for it"
  results+=("$(printf '%s' "$entry" | python3 -c '
import sys, json
e = json.load(sys.stdin); e["mediaId"] = sys.argv[1]; e["reused"] = False
print(json.dumps(e))' "$media")")
  echo "uploaded: $name (id $att_id, media $media)" >&2
done

[[ "$DRY" == 1 ]] && { echo "dry run: nothing uploaded" >&2; exit 0; }

# --- emit + merge into the per-issue map -----------------------------------
MAP_DIR="$ROOT_DIR/tmp/jira-comment"; mkdir -p "$MAP_DIR"
MAP="$MAP_DIR/$ISSUE-attachments.json"
printf '%s\n' "${results[@]}" | python3 -c '
import sys, json, os
new = [json.loads(l) for l in sys.stdin if l.strip()]
path = sys.argv[1]
old = []
if os.path.exists(path):
    try:
        old = json.load(open(path))
    except Exception:
        old = []
names = {e["filename"] for e in new}
merged = [e for e in old if e.get("filename") not in names] + new
json.dump(merged, open(path, "w"), indent=2)
print(json.dumps(new, indent=2))' "$MAP"
echo "map: $MAP" >&2
