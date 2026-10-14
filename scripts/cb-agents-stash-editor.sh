#!/usr/bin/env bash
# Devin's VISUAL/EDITOR inside cb-agents (see DevinGate in cb-agents-attach.py).
# Devin has no prompt stash and Ctrl-G is the only lossless way to read the
# draft; an empty file makes Devin keep the draft instead of submitting it.
set -u

stash_dir="${CB_AGENTS_STASH_DIR:-}"
if [ -n "$stash_dir" ] && [ -e "$stash_dir/request" ]; then
  rm -f "$stash_dir/request"
  cp "$1" "$stash_dir/stash.tmp"
  mv "$stash_dir/stash.tmp" "$stash_dir/stash"
  : > "$1"
  exit 0
fi

# Unquoted: the user's editor may carry flags (e.g. `code --wait`).
# shellcheck disable=SC2086
exec ${CB_AGENTS_REAL_EDITOR:-vi} "$@"
