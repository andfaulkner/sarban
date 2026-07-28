#!/usr/bin/env bash
# Daily retention job for cb agents — run by launchd/systemd at 08:00.
# Archives terminal jobs older than 30 days, then auto-tags untagged jobs.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
CB="$SCRIPT_DIR/../cb"

echo ""
echo "=== cb agents archive-daily: $(date -u '+%Y-%m-%dT%H:%M:%SZ') ==="

"$CB" agents archive --older-than 30d --yes 2>&1
"$CB" agents tag --auto 2>&1

echo "=== done ==="
