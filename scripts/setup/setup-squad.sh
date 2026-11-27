#!/usr/bin/env bash
# setup-squad.sh — DEPRECATED, now wraps setup-coworkers.sh
#
# This script is kept for backward compatibility.
# All functionality has moved to setup-coworkers.sh.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "⚠  setup-squad.sh is deprecated — redirecting to setup-coworkers.sh"
echo ""

exec "$SCRIPT_DIR/setup-coworkers.sh" "$@"
