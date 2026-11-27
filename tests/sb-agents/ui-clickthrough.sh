#!/usr/bin/env bash
#
# ui-clickthrough.sh — automated end-to-end UI test for `./cb agents`
# job drill-in navigation, driven through tmux against REAL claude.
#
# Verifies the two hard requirements:
#   1. Enter (and →) on a job row opens the job exactly like `claude agents`
#      does (real `claude attach` thread view);
#   2. ← inside the job returns to the ./cb agents dashboard — never to
#      Claude's built-in agents view. Ctrl+Z (detach) returns to the
#      dashboard too.
#
# Usage:
#   tests/cb-agents/ui-clickthrough.sh            # creates a scratch bg job
#   tests/cb-agents/ui-clickthrough.sh <job-id>   # reuses an existing job
#
# Requirements: tmux, claude CLI, an interactive-capable environment.
# Exit code 0 = all steps passed.

set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
T="cbui-$$"
FIXTURE="$(mktemp -d "${TMPDIR:-/tmp}/cb-agents-ui.XXXXXX")"
CREATED_JOB=""
FAILURES=0

cleanup() {
  tmux kill-session -t "$T" 2>/dev/null
  rm -rf "$FIXTURE"
}
trap cleanup EXIT

nap() { python3 -c "import time; time.sleep($1)"; }

step() { # label
  echo "── $1"
}

ok()   { echo "   PASS: $1"; }
bad()  { echo "   FAIL: $1"; FAILURES=$((FAILURES + 1)); }

wait_for() { # pattern timeout_s label
  local pat="$1" timeout="$2" label="$3" i=0
  local max=$((timeout * 4))
  while (( i < max )); do
    if tmux capture-pane -t "$T" -p 2>/dev/null | grep -qF "$pat"; then
      ok "$label"
      return 0
    fi
    nap 0.25
    (( i++ ))
  done
  bad "$label — '$pat' not seen within ${timeout}s"
  echo "   screen tail:"
  tmux capture-pane -t "$T" -p 2>/dev/null | grep -v '^$' | tail -6 | sed 's/^/   | /'
  return 1
}

assert_absent() { # pattern label
  if tmux capture-pane -t "$T" -p 2>/dev/null | grep -qF "$1"; then
    bad "$2 — '$1' IS on screen"
  else
    ok "$2"
  fi
}

# ── Job setup ───────────────────────────────────────────────────────────────

JOB_ID="${1:-}"
if [[ -z "$JOB_ID" ]]; then
  step "Creating scratch background job"
  out="$(cd "$ROOT" && claude --bg --model haiku \
    "Reply with the single word: pong. Do not use any tools." 2>&1)"
  JOB_ID="$(printf '%s\n' "$out" | sed $'s/\x1b\[[0-9;]*m//g' \
    | awk '/backgrounded/ {print $NF}')"
  if [[ -z "$JOB_ID" ]]; then
    echo "FAIL: could not create scratch job. Output was:"
    printf '%s\n' "$out" | sed 's/^/  | /'
    exit 1
  fi
  CREATED_JOB="$JOB_ID"
  echo "   job: $JOB_ID"
fi

STATE_FILE="$HOME/.claude/jobs/$JOB_ID/state.json"
step "Waiting for job $JOB_ID to reach a terminal state"
for _ in $(seq 1 120); do
  state="$(python3 -c "
import json,sys
try:
    print(json.load(open('$STATE_FILE')).get('state',''))
except Exception:
    print('')
" 2>/dev/null)"
  [[ "$state" == "done" || "$state" == "failed" || "$state" == "stopped" ]] && break
  nap 1
done
if [[ "$state" != "done" && "$state" != "failed" && "$state" != "stopped" ]]; then
  echo "FAIL: job $JOB_ID never reached a terminal state (state='$state')"
  exit 1
fi
ok "job state: $state"

# ── Fixture: a jobs dir containing only our test job ───────────────────────
mkdir -p "$FIXTURE/jobs"
cp -R "$HOME/.claude/jobs/$JOB_ID" "$FIXTURE/jobs/$JOB_ID"

DASH_ENV="CB_AGENTS_JOBS_DIR='$FIXTURE/jobs'"
DASH_ENV+=" CB_AGENTS_SIDECAR='$FIXTURE/meta.json'"
DASH_ENV+=" CB_AGENTS_ARCHIVE_DIR='$FIXTURE/archive'"
DASH_ENV+=" CB_AGENTS_ARCHIVE_LOG='$FIXTURE/archive.log'"

run_pass() { # pass_label open_key exit_mode
  local label="$1" open_key="$2" exit_mode="$3"
  step "[$label] launch ./cb agents (fixture jobs dir)"
  tmux kill-session -t "$T" 2>/dev/null
  tmux new-session -d -s "$T" -x 220 -y 50 -c "$ROOT"
  tmux send-keys -t "$T" "env $DASH_ENV '$ROOT/cb' agents" Enter

  wait_for "cb agents" 15 "dashboard title visible" || return 1
  wait_for "${JOB_ID:0:8}" 10 "job row visible" || return 1

  step "[$label] open job with $open_key"
  tmux send-keys -t "$T" "$open_key"
  wait_for "← for agents" 30 "claude thread view open (attach)" || return 1
  wait_for "pong" 10 "job conversation content visible"

  step "[$label] exit with $exit_mode"
  case "$exit_mode" in
    Left)  tmux send-keys -t "$T" Left ;;
    C-z)   tmux send-keys -t "$T" C-z ;;
  esac
  wait_for "Enter/→=open" 20 "returned to cb agents dashboard" || return 1
  assert_absent "describe a task for a new session" \
    "not sitting in claude's agents view"
  wait_for "${JOB_ID:0:8}" 5 "job row visible again"

  step "[$label] re-enter the job from the same dashboard session"
  tmux send-keys -t "$T" "$open_key"
  wait_for "← for agents" 30 "thread view opens again" || return 1
  tmux send-keys -t "$T" Left
  wait_for "Enter/→=open" 20 "← returns to dashboard again" || return 1
  assert_absent "describe a task for a new session" \
    "still not in claude's agents view"

  step "[$label] q quits the dashboard to the shell"
  tmux send-keys -t "$T" q
  local i=0 cmd=""
  while (( i < 40 )); do
    cmd="$(tmux display -t "$T" -p '#{pane_current_command}' 2>/dev/null)"
    [[ "$cmd" != *python* && "$cmd" != *claude* ]] && break
    nap 0.25
    (( i++ ))
  done
  if [[ "$cmd" != *python* && "$cmd" != *claude* ]]; then
    ok "back at shell (pane: $cmd)"
  else
    bad "dashboard did not quit (pane: $cmd)"
  fi
}

run_pass "pass 1: Enter + ←"      Enter Left
run_pass "pass 2: → + Ctrl+Z"     Right C-z

# ── Cleanup scratch job ────────────────────────────────────────────────────
if [[ -n "$CREATED_JOB" ]]; then
  step "Removing scratch job $CREATED_JOB"
  claude rm "$CREATED_JOB" >/dev/null 2>&1 \
    && ok "claude rm $CREATED_JOB" \
    || echo "   note: could not remove scratch job (left in place)"
fi

echo ""
if (( FAILURES > 0 )); then
  echo "RESULT: $FAILURES FAILURE(S)"
  exit 1
fi
echo "RESULT: ALL STEPS PASSED"
