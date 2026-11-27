#!/usr/bin/env bash
# Stand-in for scripts/claude-chain: prints the same log shapes, launches nothing.
#   FAKE_MODE=ok     both steps complete, exit 0 (default)
#   FAKE_MODE=fail   step 2 fails twice, chain aborts, exit 1
#   FAKE_MODE=stop   step 1 is stopped by the user, chain aborts, exit 0
#   FAKE_MODE=hang   step 1 launches, then the runner keeps polling
echo "ARGS: $*"
echo "Chain: Test Chain (2 steps)"
echo ""
echo "[1/2] First step is done"
echo "  launching..."
echo "backgrounded · aaaaaaaa · [C] Test Chain [1/2] First step is done"
echo "  claude agents             list sessions"
printf '\r  status: %-12s' working
case "${FAKE_MODE:-ok}" in
  hang)
    while true; do sleep 0.2; printf '\r  status: %-12s' working; done ;;
  stop)
    echo "  -> stopped by user"
    echo "Aborting chain (--stop-on-fail)"
    echo ""
    echo "=== Chain Summary ==="
    printf '  [%d] %-40s %s\n' 1 "First step is done" stopped
    printf '  [%d] %-40s %s\n' 2 "Second" not-run
    exit 0 ;;
esac
echo "  -> completed"
echo ""
echo "[2/2] Second"
echo "  launching..."
echo "backgrounded · bbbbbbbb · [C] Test Chain [2/2] Second"
printf '\r  status: %-12s' working
if [[ "${FAKE_MODE:-ok}" == fail ]]; then
  echo "  -> FAILED"
  echo "  -> retrying (attempt 2/2)..."
  echo "  launching... (attempt 2/2)"
  echo "backgrounded · cccccccc · [C] Test Chain [2/2] Second (retry 1)"
  echo "  -> FAILED"
  echo "Aborting chain (--stop-on-fail)"
  echo ""
  echo "=== Chain Summary ==="
  printf '  [%d] %-40s %s\n' 1 "First step is done" done
  printf '  [%d] %-40s %s\n' 2 "Second" failed
  echo ""
  echo "1 step(s) failed. Resume with: ./sb chain \"$1\" --resume"
  exit 1
fi
echo "  -> completed"
echo ""
echo "=== Chain Summary ==="
printf '  [%d] %-40s %s\n' 1 "First step is done" done
printf '  [%d] %-40s %s\n' 2 "Second" done
