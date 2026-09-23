#!/usr/bin/env bash
# Exercises wait_for_agent() out of scripts/claude-chain against fixture
# state.json files, with a fake clock so timeouts are instant.
#
# The function under test is extracted from the real script rather than copied,
# so these scenarios run the shipped code.

set -uo pipefail

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SELF_DIR/../.." && pwd)"
CHAIN="$REPO_ROOT/scripts/claude-chain"

command -v jq >/dev/null || { echo "jq is required"; exit 1; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# Extract the agent-lifecycle block (read_job_state, job_is_settled,
# wait_for_agent) from the real script.
FUNCS="$WORK/funcs.sh"
sed -n '/^# ─── Agent lifecycle/,/^# ─── Run steps/p' "$CHAIN" \
  | sed '$d' > "$FUNCS"
grep -q 'wait_for_agent()' "$FUNCS" || { echo "FAIL: could not extract wait_for_agent"; exit 1; }

BOLD='' DIM='' GREEN='' YELLOW='' CYAN='' RED='' RESET=''
POLL_INTERVAL=10
BLOCKED_TIMEOUT=60
SETTLE_TIMEOUT=100
HOME="$WORK/home"

# shellcheck source=/dev/null
source "$FUNCS"

PASS=0; FAIL=0
FAKE_NOW=1000
POLLS=0
MAX_POLLS=60
POLL_FILE="$WORK/polls"
CLAUDE_AGENTS_JSON='[]'
CLAUDE_AGENTS_FAILS=false
ON_POLL=":"

date() {
  if [[ "${1:-}" == "+%s" ]]; then echo "$FAKE_NOW"; else command date "$@"; fi
}

# wait_for_agent runs inside a command substitution, so the poll counter has
# to travel back to the parent through a file.
sleep() {
  POLLS=$((POLLS + 1))
  printf '%s' "$POLLS" > "$POLL_FILE"
  FAKE_NOW=$((FAKE_NOW + POLL_INTERVAL))
  if [[ "$POLLS" -gt "$MAX_POLLS" ]]; then exit 99; fi
  eval "$ON_POLL"
}

claude() {
  case "${1:-}" in
    agents)
      $CLAUDE_AGENTS_FAILS && return 1
      printf '%s\n' "$CLAUDE_AGENTS_JSON" ;;
    stop) : ;;
    *) : ;;
  esac
}

export -f date sleep claude 2>/dev/null || true

write_state() {  # write_state <id> <json>
  local id="$1"; shift
  mkdir -p "$HOME/.claude/jobs/$id"
  printf '%s\n' "$1" > "$HOME/.claude/jobs/$id/state.json"
}

reset() {
  rm -rf "$HOME"; mkdir -p "$HOME"
  FAKE_NOW=1000; POLLS=0; ON_POLL=":"; printf '0' > "$POLL_FILE"
  CLAUDE_AGENTS_JSON='[]'; CLAUDE_AGENTS_FAILS=false
}

# run <expected-rc> <name> ; fixture must already be written
run_case() {
  local want="$1" name="$2" id="${3:-aaaaaaaa}"
  local out rc
  out=$( wait_for_agent "test-agent" "$id" 2>&1 ); rc=$?
  POLLS=$(cat "$POLL_FILE")
  if [[ "$rc" -eq "$want" ]]; then
    PASS=$((PASS + 1)); printf '  ok   %s (rc=%s, polls=%s)\n' "$name" "$rc" "$POLLS"
  else
    FAIL=$((FAIL + 1))
    printf '  FAIL %s: want rc=%s got rc=%s\n' "$name" "$want" "$rc"
    printf '       output: %s\n' "$(printf '%s' "$out" | tr '\r\n' ' |' | tail -c 300)"
  fi
}

STATE_BASE='{"state":"%s","tempo":"%s","output":%s,"updatedAt":"%s","inFlight":{"tasks":%s,"queued":%s,"kinds":[]%s},"fan":%s}'
mk() { # mk state tempo output updatedAt tasks queued extra fan
  printf "$STATE_BASE" "$1" "$2" "$3" "$4" "$5" "$6" "$7" "$8"
}

echo "wait_for_agent scenarios"

# 1. output present -> complete
reset; write_state aaaaaaaa "$(mk working idle '{"result":"did the thing"}' t0 0 0 '' '[]')"
run_case 0 "output set completes the step"

# 2. state done, no output
reset; write_state aaaaaaaa "$(mk done idle null t0 0 0 '' '[]')"
run_case 0 "state=done completes the step"

# 3/4. failed and stopped
reset; write_state aaaaaaaa "$(mk failed idle null t0 0 0 '' '[]')"
run_case 1 "state=failed fails the step"
reset; write_state aaaaaaaa "$(mk stopped idle null t0 0 0 '' '[]')"
run_case 2 "state=stopped reports user stop"

# 5. THE BUG: finished agent still reporting working, nothing in flight.
reset; write_state aaaaaaaa "$(mk working idle null t0 0 0 '' '[]')"
run_case 0 "settled 'working' job completes instead of hanging"
if [[ "$POLLS" -lt 10 ]]; then
  FAIL=$((FAIL + 1)); echo "  FAIL settle fired before SETTLE_TIMEOUT (polls=$POLLS)"
else
  PASS=$((PASS + 1)); echo "  ok   settle waited out SETTLE_TIMEOUT first"
fi

# 6. genuinely working: tempo active, updatedAt frozen for ages (long tool call)
reset; write_state aaaaaaaa "$(mk working active null t0 0 0 '' '[]')"
run_case 99 "tempo=active never settles"

# 7. idle but a task is still in flight
reset; write_state aaaaaaaa "$(mk working idle null t0 1 0 '' '[]')"
run_case 99 "in-flight task blocks settling"

# 8. idle but a self-wake is scheduled
reset; write_state aaaaaaaa "$(mk working idle null t0 0 0 ',"wake":{"fires":1}' '[]')"
run_case 99 "scheduled wake blocks settling"

# 9. idle but a fan-out entry has not finished
reset; write_state aaaaaaaa "$(mk working idle null t0 0 0 '' '[{"label":"npm test","startedAt":1}]')"
run_case 99 "live fan-out entry blocks settling"

# 10. queued work blocks settling
reset; write_state aaaaaaaa "$(mk working idle null t0 0 2 '' '[]')"
run_case 99 "queued work blocks settling"

# 11. drainable monitors do not count as busy
reset; write_state aaaaaaaa "$(mk working idle null t0 1 0 ',"drainableMonitors":1' '[]')"
run_case 0 "drainable monitors still settle"

# 12. updatedAt keeps moving -> timer resets; it never settles
reset; write_state aaaaaaaa "$(mk working idle null t0 0 0 '' '[]')"
ON_POLL='write_state aaaaaaaa "$(mk working idle null t$POLLS 0 0 "" "[]")"'
run_case 99 "a moving updatedAt resets the settle timer"

# 13. moves, then freezes -> settles
reset; write_state aaaaaaaa "$(mk working idle null t0 0 0 '' '[]')"
ON_POLL='if [[ $POLLS -lt 5 ]]; then write_state aaaaaaaa "$(mk working idle null t$POLLS 0 0 "" "[]")"; fi'
run_case 0 "settles once updatedAt stops moving"

# 14. empty tempo / needs must not shift the TSV fields
reset; write_state aaaaaaaa '{"state":"working","output":null,"updatedAt":"","inFlight":{"tasks":0,"queued":0,"kinds":[]}}'
run_case 0 "absent tempo and updatedAt still parse and settle"

# 15. blocked waits out BLOCKED_TIMEOUT, then fails
reset; write_state aaaaaaaa '{"state":"blocked","tempo":"blocked","output":null,"updatedAt":"t0","needs":"rate limited — wait and retry","inFlight":{"tasks":0,"queued":0,"kinds":[]}}'
run_case 1 "blocked fails only after BLOCKED_TIMEOUT"

# 16. no state.json: falls back to the agents list
reset
CLAUDE_AGENTS_JSON='[{"name":"test-agent","state":"done"}]'
run_case 0 "falls back to the agents list when state.json is missing"

# 17. a failing `claude agents` must not abort the run (set -euo pipefail)
reset; CLAUDE_AGENTS_FAILS=true
run_case 99 "a failing agents list keeps polling instead of aborting"

echo
echo "passed: $PASS  failed: $FAIL"
[[ "$FAIL" -eq 0 ]] && echo "ALL PASS"
exit $(( FAIL > 0 ? 1 : 0 ))
