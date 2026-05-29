#!/usr/bin/env bash
# =============================================================================
# sync-all.sh — Run all sync scripts in the optimal order
#
# Branches first (local, instant), then GitHub + Jira in parallel.
#
# Usage: sync-all.sh [--quiet] [--force]
# =============================================================================

set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

QUIET=false
FORCE=false
ARGS=()
for arg in "$@"; do
  case "$arg" in
    --quiet) QUIET=true; ARGS+=(--quiet) ;;
    --force) FORCE=true; ARGS+=(--force) ;;
  esac
done

log() { [[ "$QUIET" == true ]] || wt_info "$@"; }

log "Starting full sync..."

# Phase 1: Local branch scan (blocking, instant)
bash "$WT_SCRIPTS_DIR/sync-branches.sh" "${ARGS[@]}"

# Phase 2: GitHub and Jira (sequential to avoid lock contention)
bash "$WT_SCRIPTS_DIR/sync-github.sh" "${ARGS[@]}" || wt_warn "GitHub sync had issues (non-fatal)"
bash "$WT_SCRIPTS_DIR/sync-jira.sh" "${ARGS[@]}" || wt_warn "Jira sync had issues (non-fatal)"

log "${WT_GREEN}Sync complete${WT_RESET}"
