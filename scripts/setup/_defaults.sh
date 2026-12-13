#!/usr/bin/env bash
# shellcheck shell=bash
# =============================================================================
# _defaults.sh — default values for every variable the setup libraries read
#   Source-able only. Every library under scripts/setup/ and the generators
#   under scripts/ source it at their top, so a test can source one file alone.
#   Each line only fills a variable that is unset or empty, so a caller (or a
#   test) sets any of them first. With none set, the values are what
#   ./sb setup used before these variables existed.
# =============================================================================

# Sarban's own files: the folder above scripts/ (this file is scripts/setup/).
: "${SB_CODE_ROOT:=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"

# The root being set up, and the files the functions write there.
: "${WORKSPACE:=$SB_CODE_ROOT}"
: "${CLAUDE_DIR:=$WORKSPACE/.claude}"
: "${OUTPUT_FILE:=$CLAUDE_DIR/local-repos.md}"

# The settings file the functions read and write, and its template.
: "${SB_ENV_FILE:=$WORKSPACE/.env}"
: "${SB_ENV_EXAMPLE:=$SB_CODE_ROOT/.env.example}"

# Caches (REPO_CACHE_DIR, the gh token cache).
: "${SB_TMP_DIR:=$WORKSPACE/tmp}"

# The command named in generated text and in "run ... first" messages.
: "${SB_SETUP_CMD:=./sb setup}"

# Newline-separated folders; _record_repo skips a repo equal to one or inside one.
: "${SB_EXCLUDE_ROOTS:=}"

# Plugins: where setup_plugins reads enabledPlugins, and the --scope it passes.
: "${SB_PLUGIN_SETTINGS:=$WORKSPACE/.claude/settings.json}"
: "${SB_PLUGIN_SCOPE:=project}"

# The clone URL when SB_CLONE_URL_TEMPLATE is unset; {host}, {org} and {repo}
# are replaced (clone_url_for). SB_CLONE_URL_TEMPLATE itself stays unset here
# so a caller can tell whether the user chose one.
SB_CLONE_URL_TEMPLATE_DEFAULT='git@{host}:{org}/{repo}.git'

# Left unset on purpose (read as ${VAR:-} where used):
#   SB_SETUP_DEFAULTS  1: ask_yes_no and ask_line return their default unread
#   SB_SETUP_SELECT    all, or a comma list: interactive_select takes exactly these
#   SB_SETUP_CLONE     comma list: clone_additional_repos clones exactly these

# Globals setup.sh sets before sourcing the libraries.
: "${ORG_NAME:=}"
: "${GITHUB_HOST:=github.com}"
: "${GH_AVAILABLE:=false}"
declare -p EXCLUDED_REPOS &>/dev/null || EXCLUDED_REPOS=("sarban")
