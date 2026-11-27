#!/usr/bin/env bash
# End-to-end check of the inline-image path against a real issue, then clean up.
#
# Run this ONCE on a scratch ticket you own and nobody else watches (Jira does
# not notify you about your own comments, so a sole-watcher ticket is silent).
# It uploads a tiny PNG, converts a markdown comment with an image line to ADF,
# posts it, reads it back to confirm the media node rendered, then deletes the
# comment and the attachment.
#
# Usage: selftest.sh ISSUE-KEY --yes
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
ISSUE="${1:-}"; [[ "${2:-}" == "--yes" ]] || { echo "usage: selftest.sh ISSUE-KEY --yes   (posts and deletes a comment + attachment on that issue)"; exit 1; }
[[ "$ISSUE" =~ ^[A-Z][A-Z0-9]+-[0-9]+$ ]] || { echo "bad issue key"; exit 1; }

WORK="$ROOT_DIR/tmp/jira-comment/selftest"; mkdir -p "$WORK"
PNG="$WORK/jc-selftest.png"
python3 - "$PNG" <<'PY'
import sys, zlib, struct
w = h = 16
raw = b"".join(b"\x00" + b"\x1f\x8b\x3a" * w for _ in range(h))
def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
open(sys.argv[1], "wb").write(png)
PY

echo "== 1. attach"
ATT_JSON="$(bash "$SCRIPT_DIR/jira-attach.sh" "$ISSUE" "$PNG:jc-selftest.png" --reuse)"
ATT_ID="$(printf '%s' "$ATT_JSON" | python3 -c 'import sys,json; print(json.load(sys.stdin)[0]["id"])')"

echo "== 2. markdown -> ADF"
cat > "$WORK/comment.md" <<EOF
# jira-comment self-test
This comment was posted by the jira-comment skill self-test and will be deleted.
- bullet with **bold**, \`code\`, and a key $ISSUE
![tiny green square](jc-selftest.png){width=120}
Done.
EOF
python3 "$SCRIPT_DIR/md-to-adf.py" --issue "$ISSUE" "$WORK/comment.md" > "$WORK/comment.adf.json"

echo "== 3. post"
OUT="$(bash "$SCRIPT_DIR/jira-post-comment.sh" "$ISSUE" "$WORK/comment.adf.json" 2>"$WORK/post.err")"; cat "$WORK/post.err"
CID="$(printf '%s' "$OUT" | sed -nE 's/^comment ([0-9]+):.*/\1/p')"
echo "$OUT"

echo "== 4. read back"
bash "$SCRIPT_DIR/jira-post-comment.sh" "$ISSUE" --show "$CID"

echo "== 5. cleanup"
bash "$SCRIPT_DIR/jira-post-comment.sh" "$ISSUE" --delete "$CID"
EMAIL=$(grep -E '^JIRA_EMAIL=' "$ROOT_DIR/.env" | cut -d= -f2-); TOKEN=$(grep -E '^JIRA_API_TOKEN=' "$ROOT_DIR/.env" | cut -d= -f2-); EMAIL="${EMAIL%\"}"; EMAIL="${EMAIL#\"}"; TOKEN="${TOKEN%\"}"; TOKEN="${TOKEN#\"}"
DOMAIN="${JIRA_DOMAIN:-$(grep -E '^JIRA_DOMAIN=' "$ROOT_DIR/.env" | tail -1 | cut -d= -f2- | tr -d "\"'" || true)}"; DOMAIN="${DOMAIN#https://}"; DOMAIN="${DOMAIN%/}"; DOMAIN="${DOMAIN:-your-org.atlassian.net}"
NETRC="$(mktemp)"; trap 'rm -f "$NETRC"' EXIT; printf 'machine %s login %s password %s\n' "$DOMAIN" "$EMAIL" "$TOKEN" > "$NETRC"
code="$(curl -s --netrc-file "$NETRC" -o /dev/null -w '%{http_code}' -X DELETE "https://$DOMAIN/rest/api/3/attachment/$ATT_ID")"
echo "deleted attachment $ATT_ID -> HTTP $code"
python3 - "$ROOT_DIR/tmp/jira-comment/$ISSUE-attachments.json" <<'PY'
import sys, json, os
p = sys.argv[1]
if os.path.exists(p):
    keep = [e for e in json.load(open(p)) if e.get("filename") != "jc-selftest.png"]
    if keep:
        json.dump(keep, open(p, "w"), indent=2)
    else:
        os.remove(p)
PY
rm -rf "$WORK"
echo "== PASS if 'media nodes: 1' and 'rendered <img>: 1' appeared above"
