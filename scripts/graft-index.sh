#!/usr/bin/env bash
# =============================================================================
# graft-index.sh — federation-mode graft index builder and status checker
#
# graft indexes `repos/` in graft's own "workspace" mode: each selected repo
# gets its own child graph, and `repos/graft/workspace.json` lists which
# children participate. `repos/` stays git-ignored and untouched — child
# graphs are redirected out of the repos entirely, into graft/children/<name>/,
# via a patched `contextDirFor` driven by GRAFT_CONTEXT_MAP (see patches/).
#
# Usage:
#   ./scripts/graft-index.sh build              Build every selected+present child
#   ./scripts/graft-index.sh build --background Same, detached and rate-limited (one at a time)
#   ./scripts/graft-index.sh dirs                Print each child's only-dir override, or -
#   ./scripts/graft-index.sh status              Compare the built index against the selection
#   ./scripts/graft-index.sh check               Run `graft check` over the workspace
#   ./scripts/graft-index.sh nodes               Regenerate the cross-repo bridge nodes alone
#   ./scripts/graft-index.sh nodes --background  Same, detached and rate-limited
#   ./scripts/graft-index.sh nodes-stale         Exit 1 if a federation config or package.json
#                                                is newer than the newest bridge node
#   ./scripts/graft-index.sh run -- <args>       Run any other graft CLI command with the
#                                                federation-mode environment set — this is
#                                                what `./cb graft <anything else>` calls.
#
# GRAFT_SKIP_BUILD=1 makes both --background forms exit 0 silently (used by CI/tests
# and by anything that wants to skip the background upkeep entirely).
#
# Every real graft invocation goes through run_graft(), which cd's into repos/
# and sets GRAFT_CONTEXT_MAP (plus GRAFT_NO_GITIGNORE/GRAFT_NO_IGNORE) so child
# graphs land in graft/children/<name>/ and never inside a child repo. Never
# call `graft build` with repos/ itself or with no dir argument — that would
# let graft's own workspace discovery run unguarded over every clone under
# repos/, selected or not (see the plan's Phase 3 experiments).
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE="$(dirname "$SCRIPT_DIR")"
CLAUDE_DIR="$WORKSPACE/.claude"
REPOS_DIR="$WORKSPACE/repos"
SELECTED_REPOS_FILE="$CLAUDE_DIR/selected-repos.txt"
ONLY_DIRS_CONF="$SCRIPT_DIR/graft/only-dirs.conf"
BRIDGE_NODES_SCRIPT="$SCRIPT_DIR/graft/generate-bridge-nodes.mjs"
GRAFT_DIR="$WORKSPACE/graft"
STORE="$GRAFT_DIR/children"
WS_DIR="$STORE/_workspace"
WS_CACHE_DIR="$WS_DIR/.cache"
BUILD_LOCK="$WS_CACHE_DIR/aiw-build.lock"
BUILD_LOG="$WS_CACHE_DIR/aiw-build.log"
BUILD_LOCK_STALE_SECONDS=1800
STATE_JS="$WORKSPACE/node_modules/@nanonets/graft/dist/util/state.js"
SELF="$SCRIPT_DIR/graft-index.sh"
GRAFT_CONTEXT_MAP_VALUE="$REPOS_DIR=$STORE"

# Federation config filenames the bridge-node generator (generate-bridge-nodes.mjs's
# CONFIG_CANDIDATES) looks for at a repo's root. Kept in sync by hand — there's no
# shared source of truth between the bash and the mjs.
FEDERATION_CONFIG_NAMES=(
  webpack.config.ts webpack.config.js
  rspack.config.ts rspack.config.js
  rsbuild.config.ts
  module-federation.config.ts
)

source "$SCRIPT_DIR/_load-repo-paths.sh" "$WORKSPACE"

# ─── Colors ──────────────────────────────────────────────────────────────────

if [[ -t 1 ]]; then
  BOLD=$'\033[1m' DIM=$'\033[2m' GREEN=$'\033[32m' YELLOW=$'\033[33m'
  CYAN=$'\033[36m' RED=$'\033[31m' RESET=$'\033[0m'
else
  BOLD='' DIM='' GREEN='' YELLOW='' CYAN='' RED='' RESET=''
fi

info()  { echo -e "${CYAN}▸${RESET} $*"; }
ok()    { echo -e "${GREEN}✔${RESET} $*"; }
warn()  { echo -e "${YELLOW}▸${RESET} $*" >&2; }
die()   { echo -e "${RED}✘${RESET} $*" >&2; exit 1; }

# ─── The one true way to invoke graft ───────────────────────────────────────

# Exports the three env vars every real graft invocation needs: the context
# map that redirects a child's graph to graft/children/<name>/ (and repos/
# itself to graft/children/_workspace/), and the two flags that keep graft
# from writing .gitignore/.ignore entries into a child repo (pointless once
# the graph never lands there, and `repos/` is meant to stay untouched).
graft_env() {
  export GRAFT_CONTEXT_MAP="$GRAFT_CONTEXT_MAP_VALUE"
  export GRAFT_NO_GITIGNORE=1
  export GRAFT_NO_IGNORE=1
}

# Runs `npx graft "$@"` from repos/ with the federation-mode environment set.
# Every other function in this script that talks to graft goes through this.
run_graft() {
  (
    graft_env
    cd "$REPOS_DIR"
    npx graft "$@"
  )
}

# Same, for read-only query commands (ask, grep, callers, skeleton, map, stats).
# Also points GRAFT_DIR at the workspace graph so graft reads and writes its
# session/stats state under graft/children/_workspace/.cache instead of the
# non-existent repos/graft/.cache. Never used for build: a build must not
# redirect per-child cache writes.
run_graft_query() {
  (
    graft_env
    export GRAFT_DIR="$WS_DIR"
    cd "$REPOS_DIR"
    npx graft "$@"
  )
}

# ─── Only-dir computation ────────────────────────────────────────────────────

# Look up scripts/graft/only-dirs.conf's subdir override for repo $1.
# Prints the space-separated subdir list to stdout, or nothing if there's no
# row for this repo (or no conf file at all) — meaning "index the whole repo".
lookup_subdirs() {
  local name="$1"
  [[ -f "$ONLY_DIRS_CONF" ]] || return 0
  awk -F'\t' -v n="$name" '
    /^[[:space:]]*#/ { next }
    /^[[:space:]]*$/ { next }
    $1 == n { print $2; exit }
  ' "$ONLY_DIRS_CONF"
}

# Prints, one per line, the selected repos that are present under repos/ and
# indexable (sorted, de-duplicated). Warns to stderr and skips a repo that
# lives outside repos/ ("not indexable") or has no directory on disk yet
# ("missing on disk").
list_selected_children() {
  [[ -f "$SELECTED_REPOS_FILE" ]] || die "No selected-repos.txt — run ./cb setup first."

  local -a names=()
  local repo
  while IFS= read -r repo; do
    [[ -z "$repo" ]] && continue

    local abs_path="${DIR_PATH[$repo]:-$REPOS_DIR/$repo}"
    if [[ "$abs_path" != "$REPOS_DIR"/* ]]; then
      warn "not indexable (outside repos/): $repo -> $abs_path"
      continue
    fi
    if [[ ! -d "$abs_path" ]]; then
      warn "missing on disk, skipping: repos/$repo"
      continue
    fi

    names+=("$repo")
  done < <(grep -v '^[[:space:]]*$' "$SELECTED_REPOS_FILE")

  [[ ${#names[@]} -eq 0 ]] && return 0
  printf '%s\n' "${names[@]}" | sort -u
}

# Resolves repo $1's absolute path the same way list_selected_children does.
child_path() {
  local name="$1"
  printf '%s\n' "${DIR_PATH[$name]:-$REPOS_DIR/$name}"
}

# ─── Commands ────────────────────────────────────────────────────────────────

# One line per selected+present repo: "<name><TAB><subdirs>", or "<name>\t-"
# when the repo has no only-dirs.conf override (indexed in full).
cmd_dirs() {
  local repo
  while IFS= read -r repo; do
    [[ -z "$repo" ]] && continue
    local subdirs
    subdirs="$(lookup_subdirs "$repo")"
    if [[ -z "$subdirs" ]]; then
      printf '%s\t-\n' "$repo"
    else
      printf '%s\t%s\n' "$repo" "$subdirs"
    fi
  done < <(list_selected_children)
}

# One-time cleanup of Phase 1/2 single-graph artifacts at the workspace root
# (graft/.graph, graft/.cache, graft/INDEX.md, root graft/*.md cards, every
# other dir directly under graft/ except children/, and .graft/). Safe to run
# every build — no-ops once nothing is left to remove.
cleanup_legacy_artifacts() {
  local -a removed=()

  # A graft process running at the workspace root (an unconfigured MCP server, a
  # shim graft rewrote) records sessions under graft/.cache/session/. Fold them
  # into the workspace session dir before that cache is removed so savings
  # history is not lost. Existing workspace files win.
  if [[ -d "$GRAFT_DIR/.cache/session" ]]; then
    mkdir -p "$WS_CACHE_DIR/session"
    local s
    for s in "$GRAFT_DIR/.cache/session"/*.json; do
      [[ -f "$s" ]] || continue
      [[ -e "$WS_CACHE_DIR/session/$(basename "$s")" ]] || cp "$s" "$WS_CACHE_DIR/session/"
    done
  fi

  local p
  for p in "$GRAFT_DIR/.graph" "$GRAFT_DIR/.cache" "$GRAFT_DIR/INDEX.md"; do
    [[ -e "$p" ]] && { rm -rf "$p"; removed+=("$p"); }
  done

  local f
  for f in "$GRAFT_DIR"/*.md; do
    [[ -e "$f" ]] || continue
    rm -f "$f"
    removed+=("$f")
  done

  local d base
  for d in "$GRAFT_DIR"/*/; do
    [[ -d "$d" ]] || continue
    base="$(basename "$d")"
    [[ "$base" == "children" ]] && continue
    rm -rf "$d"
    removed+=("${d%/}")
  done

  if [[ -e "$WORKSPACE/.graft" ]]; then
    rm -rf "$WORKSPACE/.graft"
    removed+=("$WORKSPACE/.graft")
  fi

  if [[ ${#removed[@]} -gt 0 ]]; then
    info "Removed Phase 1/2 artifacts:"
    printf '    %s\n' "${removed[@]}"
  fi
}

# Writes graft/children/_workspace/workspace.json — {"version":1,"children":[...]}
# sorted, matching graft's own workspace-federation format exactly (see
# node_modules/@nanonets/graft/dist/graph/workspace.js's writeWorkspace).
write_workspace_json() {
  local children_json="$1"
  mkdir -p "$WS_DIR"
  WS_DIR="$WS_DIR" CHILDREN_JSON="$children_json" node --input-type=module -e '
import { writeFileSync } from "node:fs";
const wsDir = process.env.WS_DIR;
const children = [...new Set(JSON.parse(process.env.CHILDREN_JSON))].sort();
writeFileSync(`${wsDir}/workspace.json`, JSON.stringify({ version: 1, children }, null, 2) + "\n");
'
}

# Writes graft/children/_workspace/INDEX.md — a roster of every built child
# with its scope, node/edge counts (from that child's own wiring.json meta),
# and one-liner, plus a header pointing at ./cb graft as the entry point.
write_index_md() {
  local children_json="$1"
  WS_DIR="$WS_DIR" STORE="$STORE" ONELINERS_PATH="$CLAUDE_DIR/repo-oneliners.txt" \
    CHILDREN_JSON="$children_json" node --input-type=module -e '
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const children = JSON.parse(process.env.CHILDREN_JSON);
const store = process.env.STORE;
const onelinersPath = process.env.ONELINERS_PATH;

const oneliners = new Map();
if (existsSync(onelinersPath)) {
  for (const line of readFileSync(onelinersPath, "utf8").split("\n")) {
    const idx = line.indexOf("\t");
    if (idx === -1) continue;
    oneliners.set(line.slice(0, idx).trim(), line.slice(idx + 1).trim());
  }
}

const lines = [
  "# Workspace graft index",
  "",
  "One graph per selected repo, federated from `repos/`. Every graft output path" +
    " (hits, cards, callers) is relative to `repos/` — e.g. `mfd-common/src/...`.",
  "Query it with `./cb graft <args>` from the workspace root; it sets" +
    " GRAFT_CONTEXT_MAP so child graphs land here, in `graft/children/`, and never" +
    " inside a child repo.",
  "",
  "| Repo | Nodes | Edges | Description |",
  "|---|---|---|---|",
];

for (const child of [...children].sort()) {
  const wiringPath = join(store, child, ".graph", "wiring.json");
  let nodeCount = "-";
  let edgeCount = "-";
  if (existsSync(wiringPath)) {
    try {
      const meta = JSON.parse(readFileSync(wiringPath, "utf8")).meta ?? {};
      nodeCount = meta.nodeCount ?? "-";
      edgeCount = meta.edgeCount ?? "-";
    } catch {}
  }
  const desc = oneliners.get(child) ?? "";
  lines.push(`| ${child}/ | ${nodeCount} | ${edgeCount} | ${desc} |`);
}

writeFileSync(`${process.env.WS_DIR}/INDEX.md`, lines.join("\n") + "\n");
'
}

# Writes graft/children/_workspace/.cache/aiw-only-dirs.txt — workspace-relative
# repos/<name>[/<sub>] lines, one per only-dir the selection actually covers.
# Consumed by the SessionStart grep-nudge (Step 14) to know which paths are indexed.
write_only_dirs_cache() {
  local children_json="$1"
  mkdir -p "$WS_CACHE_DIR"

  local -a lines=()
  local repo
  while IFS= read -r repo; do
    [[ -z "$repo" ]] && continue
    local subdirs
    subdirs="$(lookup_subdirs "$repo")"
    if [[ -z "$subdirs" ]]; then
      lines+=("repos/$repo")
    else
      local sub
      for sub in $subdirs; do
        lines+=("repos/$repo/$sub")
      done
    fi
  done < <(printf '%s' "$children_json" | jq -r '.[]')

  printf '%s\n' "${lines[@]}" | sort -u > "$WS_CACHE_DIR/aiw-only-dirs.txt"
}

# Refreshes graft/children/_workspace/.cache/stats.json by summing nodeCount/
# edgeCount and unioning languages across every built child's wiring.json, via
# patchStats (with GRAFT_DIR pointed at WS_DIR so it lands there instead of at
# the default repos/graft). Best-effort: warns and returns 0 when the graft
# package isn't found, rather than failing the whole build over a statusline nicety.
refresh_stats() {
  local children_json="$1"

  if [[ ! -f "$STATE_JS" ]]; then
    warn "graft package not found at $STATE_JS — skipping stats refresh"
    return 0
  fi

  GRAFT_DIR="$WS_DIR" node --input-type=module -e "
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { patchStats } from '$STATE_JS';

const children = $children_json;
const store = '$STORE';
let nodeCount = 0;
let edgeCount = 0;
const languages = new Set();

for (const child of children) {
  const wiringPath = join(store, child, '.graph', 'wiring.json');
  if (!existsSync(wiringPath)) continue;
  try {
    const meta = JSON.parse(readFileSync(wiringPath, 'utf8')).meta ?? {};
    nodeCount += meta.nodeCount ?? 0;
    edgeCount += meta.edgeCount ?? 0;
    for (const lang of meta.languages ?? []) languages.add(lang);
  } catch {}
}

patchStats('$REPOS_DIR', {
  nodeCount,
  edgeCount,
  totalCount: nodeCount,
  languages: [...languages].sort(),
  dirty: false,
  syncing: false,
  syncedAt: new Date().toISOString(),
});
" || warn "stats.json refresh failed"
}

cmd_build() {
  local -a children=()
  while IFS= read -r d; do
    children+=("$d")
  done < <(list_selected_children)

  [[ ${#children[@]} -gt 0 ]] || die "No indexable repos — check selected-repos.txt"

  cleanup_legacy_artifacts
  mkdir -p "$WS_DIR"

  info "Building graft index over ${#children[@]} repo(s)..."

  local start end elapsed
  start=$(date +%s)

  local -a wiring_lines=()
  local repo
  for repo in "${children[@]}"; do
    local abs_path
    abs_path="$(child_path "$repo")"

    local -a only_dir_args=()
    local subdirs
    subdirs="$(lookup_subdirs "$repo")"
    if [[ -n "$subdirs" ]]; then
      local sub
      for sub in $subdirs; do
        only_dir_args+=(--only-dir "$sub")
      done
    fi

    local log
    log="$(mktemp)"
    run_graft build "$abs_path" "${only_dir_args[@]}" 2>&1 | tee "$log"
    local wiring_line
    wiring_line="$(grep '✓ wiring:' "$log" | tail -1 || true)"
    rm -f "$log"
    [[ -n "$wiring_line" ]] && wiring_lines+=("$repo: $wiring_line")
  done

  local children_json
  children_json="$(printf '%s\n' "${children[@]}" | sort -u | jq -R -s -c 'split("\n") | map(select(length > 0))')"

  write_workspace_json "$children_json"
  write_index_md "$children_json"
  write_only_dirs_cache "$children_json"
  refresh_stats "$children_json"

  if [[ -f "$BRIDGE_NODES_SCRIPT" ]]; then
    info "Generating cross-repo bridge nodes..."
    node "$BRIDGE_NODES_SCRIPT"
  fi

  end=$(date +%s)
  elapsed=$((end - start))

  echo ""
  ok "Build complete in ${elapsed}s (${#children[@]} repos)"
  local wl
  for wl in "${wiring_lines[@]}"; do echo "$wl"; done
}

cmd_status() {
  local ws_json="$WS_DIR/workspace.json"
  if [[ ! -f "$ws_json" ]]; then
    echo "graft: no index yet"
    return 2
  fi

  command -v jq &>/dev/null || die "jq not found — required to read $ws_json"

  local -a indexed=()
  while IFS= read -r d; do
    [[ -n "$d" ]] && indexed+=("$d")
  done < <(jq -r '.children[]? // empty' "$ws_json" | sort -u)

  local -a current=()
  while IFS= read -r d; do
    [[ -n "$d" ]] && current+=("$d")
  done < <(list_selected_children)

  local -a added=() removed=()
  local d
  for d in "${current[@]}"; do
    printf '%s\n' "${indexed[@]:-}" | grep -qxF "$d" || added+=("$d")
  done
  for d in "${indexed[@]}"; do
    printf '%s\n' "${current[@]:-}" | grep -qxF "$d" || removed+=("$d")
  done

  local -a drifted=()
  if [[ ${#added[@]} -eq 0 && ${#removed[@]} -eq 0 ]]; then
    for d in "${current[@]}"; do
      local conf_subdirs expected
      conf_subdirs="$(lookup_subdirs "$d")"
      if [[ -z "$conf_subdirs" ]]; then
        expected="-"
      else
        expected="$(printf '%s\n' $conf_subdirs | sort | paste -sd' ' -)"
      fi

      local fp built
      fp="$(ls -t "$STORE/$d/.cache"/fingerprint.*.json 2>/dev/null | head -1 || true)"
      if [[ -z "$fp" ]]; then
        built="?"
      else
        built="$(jq -r '.onlyDirs[]? // empty' "$fp" | sort | paste -sd' ' -)"
        [[ -z "$built" ]] && built="-"
      fi

      [[ "$built" != "$expected" ]] && drifted+=("~ $d: expected [$expected] built [$built]")
    done
  fi

  if [[ ${#added[@]} -eq 0 && ${#removed[@]} -eq 0 && ${#drifted[@]} -eq 0 ]]; then
    ok "graft: in sync (${#current[@]} repos)"
    return 0
  fi

  for d in "${added[@]}"; do echo "+ $d"; done
  for d in "${removed[@]}"; do echo "- $d"; done
  for d in "${drifted[@]}"; do echo "$d"; done
  return 1
}

cmd_check() {
  run_graft check
}

cmd_nodes() {
  [[ -f "$BRIDGE_NODES_SCRIPT" ]] || die "Bridge node generator not found: $BRIDGE_NODES_SCRIPT"
  node "$BRIDGE_NODES_SCRIPT"
}

cmd_run() {
  [[ "${1:-}" == "--" ]] && shift
  run_graft_query "$@"
}

cmd_stats() {
  run_graft_query stats "$@"
}

# ─── Background upkeep (locking) ─────────────────────────────────────────────

# True (exit 0) if $BUILD_LOCK exists and is older than $BUILD_LOCK_STALE_SECONDS.
_build_lock_stale() {
  local mtime now
  mtime="$(stat -f %m "$BUILD_LOCK" 2>/dev/null || stat -c %Y "$BUILD_LOCK" 2>/dev/null)" || return 0
  now=$(date +%s)
  (( now - mtime >= BUILD_LOCK_STALE_SECONDS ))
}

# Acquires the build lock (mkdir-based, so it's atomic). Removes a stale
# (>30min) lock first. Returns 1 without side effects if a live lock is held.
_acquire_build_lock() {
  mkdir -p "$WS_CACHE_DIR"
  if [[ -d "$BUILD_LOCK" ]]; then
    if _build_lock_stale; then
      rm -rf "$BUILD_LOCK"
    else
      return 1
    fi
  fi
  mkdir "$BUILD_LOCK" 2>/dev/null || return 1
  return 0
}

cmd_build_background() {
  [[ "${GRAFT_SKIP_BUILD:-}" == "1" ]] && return 0
  _acquire_build_lock || return 0
  nohup bash -c 'trap "rmdir \"$1\" 2>/dev/null" EXIT; "$2" build' _ "$BUILD_LOCK" "$SELF" \
    >> "$BUILD_LOG" 2>&1 &
  disown
  echo "graft: rebuilding index in the background"
}

cmd_nodes_background() {
  [[ "${GRAFT_SKIP_BUILD:-}" == "1" ]] && return 0
  _acquire_build_lock || return 0
  nohup bash -c 'trap "rmdir \"$1\" 2>/dev/null" EXIT; "$2" nodes' _ "$BUILD_LOCK" "$SELF" \
    >> "$BUILD_LOG" 2>&1 &
  disown
  echo "graft: refreshing cross-repo nodes in the background"
}

# Exit 1 when no graft/children/*/xrepo-*.md exists yet, or when a federation
# config or package.json under a selected repo's root is newer than the newest
# one. Exit 0 otherwise. Only stats a handful of known filenames — no
# directory walk — so this stays well under a second even on the full selection.
cmd_nodes_stale() {
  local -a nodes=("$STORE"/*/xrepo-*.md)
  [[ -e "${nodes[0]}" ]] || return 1

  local newest
  newest="$(ls -t "$STORE"/*/xrepo-*.md 2>/dev/null | head -1)"
  [[ -n "$newest" ]] || return 1

  local -a check_paths=()
  if [[ -f "$SELECTED_REPOS_FILE" ]]; then
    local repo
    while IFS= read -r repo; do
      [[ -z "$repo" ]] && continue
      local abs_path="${DIR_PATH[$repo]:-$REPOS_DIR/$repo}"
      [[ -d "$abs_path" ]] || continue

      local candidate
      for candidate in "${FEDERATION_CONFIG_NAMES[@]}" package.json; do
        [[ -f "$abs_path/$candidate" ]] && check_paths+=("$abs_path/$candidate")
      done

      if [[ "$repo" == "payment-sdk-workspaces" && -d "$abs_path/packages" ]]; then
        local pkg_json
        while IFS= read -r pkg_json; do
          check_paths+=("$pkg_json")
        done < <(find "$abs_path/packages" -maxdepth 2 -name package.json \
          -not -path '*/node_modules/*' 2>/dev/null)
      fi
    done < <(grep -v '^[[:space:]]*$' "$SELECTED_REPOS_FILE")
  fi

  [[ ${#check_paths[@]} -eq 0 ]] && return 0

  if find "${check_paths[@]}" -newer "$newest" -print -quit 2>/dev/null | grep -q .; then
    return 1
  fi
  return 0
}

cmd_savings() {
  local session_dir="$WS_DIR/.cache/session"
  local legacy_dir="$WORKSPACE/graft/.cache/session"

  if [[ ! -d "$session_dir" && ! -d "$legacy_dir" ]]; then
    echo "No session data yet."
    return
  fi

  # --trend or --weekly: delegate to the node aggregation script
  if [[ "${1:-}" == "--trend" || "${1:-}" == "--weekly" ]]; then
    local -a agg_args=()
    [[ -d "$session_dir" ]] && agg_args+=("$session_dir")
    [[ -d "$legacy_dir" ]] && agg_args+=("$legacy_dir")
    for arg in "$@"; do
      [[ "$arg" == "--weekly" ]] && agg_args+=("--weekly")
    done
    node "$SCRIPT_DIR/graft/aggregate-sessions.mjs" "${agg_args[@]}"
    return
  fi

  command -v jq &>/dev/null || die "jq not found"

  local -a all_files=()
  local -A seen_ids=()

  # Federation path first (preferred), then legacy, deduplicating by session ID
  for dir in "$session_dir" "$legacy_dir"; do
    [[ -d "$dir" ]] || continue
    for f in "$dir"/*.json; do
      [[ -f "$f" ]] || continue
      local sid
      sid="$(basename "$f" .json)"
      if [[ -z "${seen_ids[$sid]:-}" ]]; then
        seen_ids[$sid]=1
        all_files+=("$f")
      fi
    done
  done

  if [[ ${#all_files[@]} -eq 0 ]]; then
    echo "No session data yet."
    return
  fi

  local total_saved=0 total_billed=0 total_graft=0 total_source=0 session_count=0

  printf "${BOLD}%-14s %10s %10s %8s %8s %10s${RESET}\n" \
    "Session" "Billed" "Saved" "%" "gReads" "sReads"
  printf '%.0s─' {1..66}; echo ""

  for f in "${all_files[@]}"; do
    local sid saved billed greads sreads pct
    sid="$(basename "$f" .json)"
    saved="$(jq -r '.savedTokens // 0' "$f")"
    billed="$(jq -r '.inputTokensBilled // 0' "$f")"
    greads="$(jq -r '.graftReads // 0' "$f")"
    sreads="$(jq -r '.sourceReads // 0' "$f")"

    [[ "$billed" == "null" ]] && billed=0
    [[ "$saved" == "null" ]] && saved=0
    [[ "$greads" == "null" ]] && greads=0
    [[ "$sreads" == "null" ]] && sreads=0

    if (( billed > 0 )); then
      pct="$(awk "BEGIN { printf \"%.1f\", ($saved / ($billed + $saved)) * 100 }")"
    else
      pct="0.0"
    fi

    local short_sid="${sid:0:12}.."

    printf "%-14s %10s %10s %7s%% %8s %10s\n" \
      "$short_sid" \
      "$(printf "%'d" "$billed" 2>/dev/null || echo "$billed")" \
      "$(printf "%'d" "$saved" 2>/dev/null || echo "$saved")" \
      "$pct" "$greads" "$sreads"

    total_saved=$((total_saved + saved))
    total_billed=$((total_billed + billed))
    total_graft=$((total_graft + greads))
    total_source=$((total_source + sreads))
    session_count=$((session_count + 1))
  done

  printf '%.0s─' {1..66}; echo ""

  local total_pct="0.0"
  if (( total_billed > 0 )); then
    total_pct="$(awk "BEGIN { printf \"%.1f\", ($total_saved / ($total_billed + $total_saved)) * 100 }")"
  fi

  printf "${BOLD}%-14s %10s %10s %7s%% %8s %10s${RESET}\n" \
    "TOTAL ($session_count)" \
    "$(printf "%'d" "$total_billed" 2>/dev/null || echo "$total_billed")" \
    "$(printf "%'d" "$total_saved" 2>/dev/null || echo "$total_saved")" \
    "$total_pct" "$total_graft" "$total_source"
}

cmd_help() {
  cat <<EOF
Usage: ./cb graft <command>

Build or query the graft code graph over the selected repos, federated from
repos/ (graft's own workspace mode — each repo is its own child graph under
graft/children/<name>/, never inside the repo itself).

Commands:
  build              Build every selected, present repo into its own child graph
  build --background Same, detached and lock-serialized; prints one line, exits immediately
  dirs               Print each repo's only-dir override, one "<name><TAB><dirs|->" per line
  status             Compare the built index against the current selection
  check              Run graft check across the workspace
  nodes              Regenerate the cross-repo bridge nodes alone
  nodes --background Same, detached and lock-serialized; prints one line, exits immediately
  nodes-stale        Exit 1 if a federation config/package.json is newer than the newest node
  savings            Show token savings across sessions (billed, saved, % saved, read counts)
  savings --trend    Show savings grouped by day (adoption ratio, graft turns, caveats)
  savings --weekly   Same, grouped by ISO week
  stats              Show the latest session's graft-vs-source mix and tokens saved
  run -- <args>      Run any other graft CLI command (ask, grep, callers, skeleton, map, ...)
                     with the federation-mode environment set
  -h                 Show this help

Any command not in this list (./cb graft ask ..., ./cb graft map, ...) is
equivalent to run -- <args>. GRAFT_SKIP_BUILD=1 makes both --background forms
exit 0 silently.
EOF
}

# ─── Main ────────────────────────────────────────────────────────────────────

main() {
  local cmd="${1:-help}"
  shift || true

  case "$cmd" in
    build)
      if [[ "${1:-}" == "--background" ]]; then
        cmd_build_background
      else
        cmd_build "$@"
      fi
      ;;
    dirs)           cmd_dirs "$@" ;;
    status)         cmd_status "$@" ;;
    check)          cmd_check "$@" ;;
    nodes)
      if [[ "${1:-}" == "--background" ]]; then
        cmd_nodes_background
      else
        cmd_nodes "$@"
      fi
      ;;
    nodes-stale)    cmd_nodes_stale "$@" ;;
    savings)        cmd_savings "$@" ;;
    stats)          cmd_stats "$@" ;;
    run)            cmd_run "$@" ;;
    -h|--help|help) cmd_help ;;
    *)
      echo -e "${RED}Unknown command: $cmd${RESET}" >&2
      cmd_help >&2
      exit 1
      ;;
  esac
}

main "$@"
