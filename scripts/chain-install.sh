#!/usr/bin/env bash
# chain-install — make chains and global skills usable from any repository.
#
# Usage:
#   ./sb chain-install [options]
#
# Creates symlinks into this checkout, so they stay current with it:
#   <bin-dir>/claude-chain         -> scripts/claude-chain    (the runner)
#   <bin-dir>/chain-watch          -> scripts/chain-watch.py  (detached launch + watch)
#   <skills-dir>/create-chain      -> .claude/skills/create-chain
#   <skills-dir>/feature-chain     -> .claude/skills/feature-chain
#   <skills-dir>/scrape-site       -> .claude/skills/scrape-site
#
# After that, `claude-chain <file>` runs a chain from any repo, and
# /create-chain, /feature-chain, and /scrape-site are available in every
# Claude Code session.
#
# Options:
#   --status          Show what is linked and stop
#   --uninstall       Remove the links (only ones that point into this checkout)
#   --force           Replace a link that points elsewhere; move a real file or
#                     directory aside as <name>.bak-<timestamp>
#
# A `claude-chain` or `chain-watch` shim written by `sarban install` (marked
# `# sarban-shim`) is replaced by the link without --force; --uninstall leaves
# such a shim alone.
#   --bin-dir DIR     Where the command goes (default: ~/.local/bin, or
#                     $CHAIN_INSTALL_BIN_DIR)
#   --skills-dir DIR  Where the skill goes (default: ~/.claude/skills, under
#                     $CLAUDE_CONFIG_DIR when that is set)
#   -h, --help        Show this help

set -euo pipefail

SELF_DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SELF_DIR/.." && pwd)"

BIN_DIR="${CHAIN_INSTALL_BIN_DIR:-$HOME/.local/bin}"
SKILLS_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills"
MODE=install
FORCE=false

usage() {
  sed -nE '2,/^$/s/^# ?//p' "$0"
  exit "${1:-0}"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --status)     MODE=status; shift ;;
    --uninstall)  MODE=uninstall; shift ;;
    --force)      FORCE=true; shift ;;
    --bin-dir)    BIN_DIR="${2:?--bin-dir needs a directory}"; shift 2 ;;
    --skills-dir) SKILLS_DIR="${2:?--skills-dir needs a directory}"; shift 2 ;;
    -h|--help)    usage 0 ;;
    *)            echo "Unknown option: $1" >&2; usage 1 ;;
  esac
done

# link<TAB>target pairs
LINKS=(
  "$BIN_DIR/claude-chain	$ROOT/scripts/claude-chain"
  "$BIN_DIR/chain-watch	$ROOT/scripts/chain-watch.py"
  "$SKILLS_DIR/create-chain	$ROOT/.claude/skills/create-chain"
  "$SKILLS_DIR/feature-chain	$ROOT/.claude/skills/feature-chain"
  "$SKILLS_DIR/scrape-site	$ROOT/.claude/skills/scrape-site"
)

# True when $1 is a shim written by `sarban install` (scripts/sbagents-install.py):
# a plain file with the marker comment in its first lines.
is_sarban_shim() {
  [[ -f "$1" && ! -L "$1" ]] && head -n 3 "$1" 2>/dev/null | grep -q '^# sarban-shim'
}

# Print one of: linked | missing | other-link | shim | not-a-link
link_state() {
  local link="$1" target="$2"
  if [[ -L "$link" ]]; then
    if [[ "$(readlink "$link")" == "$target" ]]; then echo linked; else echo other-link; fi
  elif is_sarban_shim "$link"; then
    echo shim
  elif [[ -e "$link" ]]; then
    echo not-a-link
  else
    echo missing
  fi
}

describe() {
  local link="$1" target="$2"
  case "$(link_state "$link" "$target")" in
    linked)     echo "  ok       $link -> $target" ;;
    missing)    echo "  missing  $link" ;;
    other-link) echo "  other    $link -> $(readlink "$link") (not this checkout)" ;;
    shim)       echo "  shim     $link runs sarban (an install links it to this checkout)" ;;
    not-a-link) echo "  other    $link is a real file or directory, not a link" ;;
  esac
}

path_note() {
  case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *)
      echo ""
      echo "Note: $BIN_DIR is not on your PATH. Add this to your shell profile:"
      echo "  export PATH=\"$BIN_DIR:\$PATH\""
      ;;
  esac
}

failed=0

for pair in "${LINKS[@]}"; do
  link="${pair%%	*}"
  target="${pair#*	}"
  state="$(link_state "$link" "$target")"

  case "$MODE" in
    status)
      describe "$link" "$target"
      [[ "$state" == linked ]] || failed=1
      ;;

    uninstall)
      if [[ "$state" == linked ]]; then
        rm "$link"
        echo "  removed  $link"
      elif [[ "$state" == shim ]]; then
        echo "  skipped  $link (a sarban shim; sarban's own uninstall removes it)"
      else
        echo "  skipped  $link (not a link into this checkout)"
      fi
      ;;

    install)
      if [[ ! -e "$target" ]]; then
        echo "  error    $target does not exist" >&2
        failed=1
        continue
      fi
      case "$state" in
        linked)
          echo "  ok       $link (already linked)"
          continue ;;
        other-link)
          if ! $FORCE; then
            echo "  skipped  $link points to $(readlink "$link"); pass --force to replace it" >&2
            failed=1
            continue
          fi
          rm "$link" ;;
        shim)
          # Ours to replace: the link runs this checkout's live code.
          rm "$link"
          echo "  replaced $link (a sarban shim)" ;;
        not-a-link)
          if ! $FORCE; then
            echo "  skipped  $link exists and is not a link; pass --force to move it aside" >&2
            failed=1
            continue
          fi
          backup="$link.bak-$(date +%Y%m%d-%H%M%S)"
          mv "$link" "$backup"
          echo "  moved    $link -> $backup" ;;
      esac
      mkdir -p "$(dirname "$link")"
      ln -s "$target" "$link"
      echo "  linked   $link -> $target"
      ;;
  esac
done

case "$MODE" in
  install)
    path_note
    if [[ "$failed" -eq 0 ]]; then
      echo ""
      echo "Done. From any repo: claude-chain <chain-file>, chain-watch, and /create-chain, /feature-chain, /scrape-site in Claude Code."
    fi
    ;;
  status)
    path_note
    ;;
esac

exit "$failed"
