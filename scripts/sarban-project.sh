#!/usr/bin/env bash
# =============================================================================
# sarban-project.sh — the `sarban` commands that work on the current folder
#
# `sarban setup`, `sarban git …`, `sarban status` and the rest come here
# (scripts/sbagents.py forwards them). The code is this file's own code root
# (a Sarban checkout or an unpacked bundle); the folder is the current one.
#
# Usage:
#   sarban-project.sh setup [options]          set up this folder (setup-project.sh)
#   sarban-project.sh git <args>               any sb-git command, across the repos
#   sarban-project.sh status|branches|changes|pull [args]
#   sarban-project.sh regenerate-context [args]
#
# The git commands and regenerate-context need a polyrepo workspace set up by
# `sarban setup`. In a Sarban checkout they point at ./sb instead.
# See docs/todos/todo-sarban-project-setup.md, Part 5.
# =============================================================================

set -euo pipefail

# sb-git and the setup scripts use associative arrays: bash 4+. macOS ships
# 3.2 as /bin/bash.
if (( BASH_VERSINFO[0] < 4 )); then
  for _b in /opt/homebrew/bin/bash /usr/local/bin/bash; do
    [[ -x "$_b" ]] && exec "$_b" "$0" "$@"
  done
  echo "sarban: bash 4 or newer is needed (found $BASH_VERSION). Install it with: brew install bash" >&2
  exit 1
fi

SCRIPTS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SB_CODE_ROOT="$(dirname "$SCRIPTS_DIR")"
: "${SB_HELPER:=$SCRIPTS_DIR/sb-agents-helper.py}"

NOT_POLYREPO="not in a Sarban polyrepo workspace (run: sarban setup)"

usage() {
  cat <<'EOF'
sarban commands for the current folder:
  sarban setup [options]             set up Sarban here, or run setup again
                                     (sarban setup -h for the options)
  sarban git <cmd> [args]            git across the workspace's repos
                                     (status, branches, changes, diff, pull, checkout, log, pr)
  sarban status | branches | changes | pull
                                     short for sarban git <cmd>
  sarban regenerate-context [--all | --repo-details | --integration-map]
                                     rebuild repo-details.md and integration-map/

The git commands and regenerate-context work in a polyrepo workspace that
`sarban setup` made. In a Sarban checkout use ./sb instead.
EOF
}

# read_state — set KIND, STATUS, TYPE and ROOT from `setup state --json` for
# the current folder.
read_state() {
  local json
  json=$(python3 "$SB_HELPER" setup state --json --dir "$PWD") || {
    echo "sarban: could not read the setup state of $PWD" >&2
    exit 1
  }
  eval "$(python3 -c '
import json, shlex, sys
d = json.loads(sys.argv[1])
for key in ("kind", "status", "type", "root"):
    print("%s=%s" % (key.upper(), shlex.quote(str(d.get(key) or ""))))
' "$json")"
}

# need_polyrepo CMD — exit 1 unless the current folder is in a polyrepo
# workspace set up by `sarban setup`. In a Sarban checkout, say to use ./sb.
need_polyrepo() {
  local cmd="$1"
  read_state
  if [[ "$KIND" == checkout ]]; then
    echo "sarban: $ROOT is a Sarban checkout: use ./sb $cmd there" >&2
    exit 1
  fi
  if [[ "$STATUS" != done || "$TYPE" != polyrepo ]]; then
    echo "sarban: $NOT_POLYREPO" >&2
    exit 1
  fi
}

# workspace_env ROOT — the variables a polyrepo root's scripts read: its own
# settings file and tmp folder, and the command named in their messages.
workspace_env() {
  export SB_WORKSPACE="$1"
  export SB_ENV_FILE="$1/.sarban/.env"
  export SB_TMP_DIR="$1/.sarban/tmp"
  export SB_SETUP_CMD="sarban setup"
}

main() {
  local cmd="${1:-}"
  [[ $# -gt 0 ]] && shift
  case "$cmd" in
    ""|-h|--help|help)
      usage
      ;;
    setup)
      exec "$BASH" "$SCRIPTS_DIR/setup/setup-project.sh" "$@"
      ;;
    git)
      need_polyrepo git
      workspace_env "$ROOT"
      exec "$BASH" "$SCRIPTS_DIR/sb-git" "$@"
      ;;
    status|branches|changes|pull)
      need_polyrepo "$cmd"
      workspace_env "$ROOT"
      exec "$BASH" "$SCRIPTS_DIR/sb-git" "$cmd" "$@"
      ;;
    regenerate-context)
      need_polyrepo regenerate-context
      workspace_env "$ROOT"
      exec "$BASH" "$SCRIPTS_DIR/regenerate-context.sh" "$@"
      ;;
    *)
      echo "sarban: unknown command: $cmd" >&2
      usage >&2
      exit 2
      ;;
  esac
}

main "$@"
