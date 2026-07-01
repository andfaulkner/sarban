#!/usr/bin/env bash
# Cloudbeds test-property catalog — refresh pipeline.
# Run on demand, or from cron (see README). Idempotent, re-runnable.
#
#   ./refresh.sh static     # re-fetch Confluence + re-merge bookmarks/CSV -> out/ (no auth needed beyond Jira token)
#   ./refresh.sh enrich     # DB-first metadata enrichment (+ browser fallback) -> out/   (needs VPN + AWS SSO)
#   ./refresh.sh render     # regenerate the skill md snapshot from out/
#   ./refresh.sh publish    # push out/ to automation-hub hub/properties branch (+ render)
#   ./refresh.sh all        # static -> enrich -> render
#
# Config via env (defaults shown):
#   BOOKMARKS=<path-to-browser-bookmarks-export.html>   CONFLUENCE_DIR=./confluence_cache   CDP=9242
set -euo pipefail
cd "$(dirname "$0")"
nice_run() { nice -n 19 ionice -c3 "$@" 2>/dev/null || "$@"; }

BOOKMARKS="${BOOKMARKS:-}"  # browser bookmarks export; export BOOKMARKS=<path> to include it (merge skips it if unset)
CONFLUENCE_DIR="${CONFLUENCE_DIR:-./confluence_cache}"
CDP="${CDP:-9242}"
CSV="${CSV:-../../../tests/mock-data/example-hotels.csv}"
# Confluence test-property pages to harvest (FISDOC/PAYM/REP/AC/QA). Extend here.
CONFLUENCE_PAGES=(4126736387 3062661130 3007774754 2823815227 89817089)
SECRETS="${ENV_SECRETS_FILE:-$HOME/.config/secrets/personal.env}"

log() { printf '[refresh %s] %s\n' "$(date +%H:%M:%S)" "$*" >&2; }

fetch_confluence() {
  mkdir -p "$CONFLUENCE_DIR"
  # shellcheck disable=SC1090
  source "$SECRETS"
  : "${JIRA_EMAIL:?need JIRA_EMAIL}" "${JIRA_TOKEN:?need JIRA_TOKEN}"
  for pid in "${CONFLUENCE_PAGES[@]}"; do
    log "fetch confluence $pid"
    curl -sS -u "$JIRA_EMAIL:$JIRA_TOKEN" \
      "https://cloudbeds.atlassian.net/wiki/api/v2/pages/${pid}?body-format=storage" \
      -o "$CONFLUENCE_DIR/${pid}.json" || log "WARN: confluence $pid fetch failed"
  done
}

do_static() {
  local bookmarks_arg=()
  if [[ -z "$BOOKMARKS" ]]; then log "no BOOKMARKS export set — merging without bookmarks (set BOOKMARKS=<path> to include)"
  elif [[ ! -f "$BOOKMARKS" ]]; then log "WARN: BOOKMARKS=$BOOKMARKS not found — merging without it"
  else bookmarks_arg=(--bookmarks "$BOOKMARKS"); fi
  fetch_confluence
  log "merging sources -> out/"
  nice_run node build-catalog.mjs "${bookmarks_arg[@]}" --confluence "$CONFLUENCE_DIR" --csv "$CSV"
}

do_enrich() {
  # DB-FIRST. Requires VPN + AWS SSO (interactive) — NOT pure-cron friendly until a
  # service-account/API-key path exists (see README). enrich-db.mjs is the primary
  # source; the browser probe is the last-resort fallback for gaps.
  if [[ -t 0 || -n "${ALLOW_NONINTERACTIVE_ENRICH:-}" ]]; then
    if [[ -f enrich-db.mjs ]]; then log "DB enrich"; nice_run node enrich-db.mjs "$@" || log "WARN: db enrich failed"; else
      log "enrich-db.mjs not built yet — DB-first stage is the next deliverable (schema discovery + bulk SQL)"; fi
    # browser fallback only fills fields the DB couldn't (and only if 9242 is up + auth-keeper present)
    if ss -tln 2>/dev/null | grep -q ":$CDP"; then
      log "browser fallback probe (last resort) on :$CDP"
      nice_run node probe-property.mjs --cdp "$CDP" "$@" || log "WARN: browser probe failed"
    else log "snap Chromium :$CDP not up — skipping browser fallback"; fi
  else
    log "SKIP enrich: needs interactive VPN/SSO. Re-run with a fresh SSO session, or set ALLOW_NONINTERACTIVE_ENRICH=1."
  fi
}

do_render() { log "render skill md"; nice_run node render-skill-md.mjs; }

do_publish() {
  do_render
  # publish failures MUST propagate — a swallowed failure reports "done" while the canonical
  # hub/properties branch stayed stale, leaving consumers on old catalog data.
  if [[ -f publish-hub.mjs ]]; then log "publish -> hub/properties"; nice_run node publish-hub.mjs || { log "ERROR: publish failed"; exit 1; }; else
    log "publish-hub.mjs not built yet — writes out/ to the automation-hub hub/properties branch via GitHub API"; fi
}

case "${1:-all}" in
  static) do_static ;;
  enrich) shift; do_enrich "$@" ;;
  render) do_render ;;
  publish) do_publish ;;
  all) do_static; do_enrich; do_render ;;
  *) echo "usage: $0 {static|enrich|render|publish|all}" >&2; exit 2 ;;
esac
log "done: ${1:-all}"
