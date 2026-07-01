#!/usr/bin/env bash
# Populates the DIR_PATH associative array from .claude/selected-repo-paths.txt.
# Usage: source path/to/_load-repo-paths.sh <workspace-root>

declare -A DIR_PATH=()
_lrp_file="${1:?Usage: source _load-repo-paths.sh <workspace-root>}/.claude/selected-repo-paths.txt"
if [[ -f "$_lrp_file" ]]; then
  while IFS=$'\t' read -r _lrp_name _lrp_path; do
    [[ -z "$_lrp_name" || -z "$_lrp_path" ]] && continue
    DIR_PATH["$_lrp_name"]="$_lrp_path"
  done < "$_lrp_file"
fi
unset _lrp_file _lrp_name _lrp_path
