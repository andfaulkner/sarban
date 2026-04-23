#!/usr/bin/env bash
# Test harness: extracts the `install_pinchtab` function from setup.sh and
# invokes it with stub helpers. Runs inside a clean container so the host's
# pinchtab install state doesn't affect results.

set -euo pipefail

# Stub out setup.sh's colored-output helpers so we can read plain text from logs.
info()  { echo "INFO: $*"; }
warn()  { echo "WARN: $*"; }
error() { echo "ERROR: $*" >&2; }
ok()    { echo "OK: $*"; }
export -f info warn error ok

# Extract just the install_pinchtab function from setup.sh — sourcing the whole
# file would trigger main() at the bottom, which runs the full setup flow.
FUNC_SRC=$(awk '/^install_pinchtab\(\) \{$/,/^\}$/' /test/setup.sh)
if [[ -z "$FUNC_SRC" ]]; then
  echo "ERROR: install_pinchtab function not found in setup.sh" >&2
  exit 2
fi

eval "$FUNC_SRC"

# Print a marker so the test can verify harness actually ran the function
echo "=== INSTALL_PINCHTAB START ==="
install_pinchtab
echo "=== INSTALL_PINCHTAB END ==="

# Verify pinchtab ended up on PATH and is executable
if command -v pinchtab >/dev/null 2>&1; then
  echo "BINARY_PRESENT: $(command -v pinchtab)"
  echo "VERSION_OUTPUT: $(pinchtab --version 2>&1 || echo VERSION_FAILED)"
else
  echo "BINARY_MISSING"
fi
