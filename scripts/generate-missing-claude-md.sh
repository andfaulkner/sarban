#!/usr/bin/env bash
# =============================================================================
# generate-missing-claude-md.sh — Generate CLAUDE.md for repos that lack one
#
# Uses Claude to read each repo's README.md and package.json and produce a
# CLAUDE.md with project overview, commands, architecture, and coding rules.
# Only targets repos that don't already have a CLAUDE.md.
#
# Can be sourced by setup.sh (inherits its variables) or run standalone.
#
# Usage:
#   ./scripts/generate-missing-claude-md.sh [--force]
# =============================================================================

# ─── Bootstrap when run directly ─────────────────────────────────────────────

if [[ -z "${WORKSPACE:-}" ]]; then
  set -euo pipefail

  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  WORKSPACE="$(dirname "$SCRIPT_DIR")"

  # setup.sh populates DIR_PATH in-process; a standalone run rebuilds it
  # from the same basename→path map cb-git reads, so external/worktree
  # repos resolve to their real location. Declared either way so the
  # `${DIR_PATH[$repo]:-…}` lookups below are safe under `set -u`.
  declare -A DIR_PATH=()
  paths_file="$WORKSPACE/.claude/selected-repo-paths.txt"
  if [[ -f "$paths_file" ]]; then
    while IFS=$'\t' read -r repo_name repo_abs_path; do
      [[ -z "$repo_name" || -z "$repo_abs_path" ]] && continue
      DIR_PATH["$repo_name"]="$repo_abs_path"
    done < "$paths_file"
  fi
  unset paths_file repo_name repo_abs_path

  if [[ -t 1 ]]; then
    BOLD='\033[1m' DIM='\033[2m' GREEN='\033[32m' YELLOW='\033[33m'
    CYAN='\033[36m' RED='\033[31m' RESET='\033[0m'
  else
    BOLD='' DIM='' GREEN='' YELLOW='' CYAN='' RED='' RESET=''
  fi

  info()  { echo -e "${CYAN}▸${RESET} $*"; }
  ok()    { echo -e "${GREEN}✔${RESET} $*"; }
  warn()  { echo -e "${YELLOW}▸${RESET} $*"; }
fi

# ─── Generate ───────────────────────────────────────────────────────────────

generate_missing_claude_md() {
  local force="${1:-}"
  local repos_file="$WORKSPACE/.claude/selected-repos.txt"

  if ! command -v claude &>/dev/null; then
    warn "claude CLI not found — skipping CLAUDE.md generation for repos"
    return
  fi

  if [[ ! -f "$repos_file" ]]; then
    warn "No selected-repos.txt found — run ./cb setup first"
    return
  fi

  # Find repos missing CLAUDE.md
  local -a missing=()
  while IFS= read -r repo; do
    [[ -z "$repo" ]] && continue
    local dir="${DIR_PATH[$repo]:-$WORKSPACE/repos/$repo}"
    [[ ! -d "$dir" ]] && continue
    if [[ "$force" == "--force" ]] || [[ ! -f "$dir/CLAUDE.md" ]]; then
      missing+=("$repo")
    fi
  done < "$repos_file"

  if [[ ${#missing[@]} -eq 0 ]]; then
    ok "All selected repos have CLAUDE.md"
    return
  fi

  info "Generating CLAUDE.md for ${#missing[@]} repo(s) missing one..."

  local generated=0 failed=0
  for repo in "${missing[@]}"; do
    local dir="${DIR_PATH[$repo]:-$WORKSPACE/repos/$repo}"
    local tmp_out="$dir/.CLAUDE.md.tmp"
    rm -f "$tmp_out"

    local prompt
    prompt="$(cat <<PROMPT_EOF
You are generating a CLAUDE.md file for the repository at ${dir}/.

Read these files in ${dir}/ (skip any that don't exist):
- README.md
- package.json
- .eslintrc.* or biome.json/biome.jsonc
- webpack.config.* or rspack.config.* or rollup.config.*
- tsconfig.json
- Dockerfile or docker-compose.yml

Based on what you find, write a CLAUDE.md file to ${dir}/.CLAUDE.md.tmp with this structure:

# CLAUDE.md

This file provides guidance to Claude Code when working with code in this repository.

## Project Overview

<2-4 sentences: what this repo does, its role in the Cloudbeds ecosystem, key technologies>

## Development Commands

<List the actual npm scripts / make targets / CLI commands found in package.json or docs. Format as:>
- \`npm run <script>\` — <what it does>

## Architecture

<3-6 bullet points about the codebase structure, frameworks, patterns, and key directories>

## Code Standards

<Numbered list of 4-8 rules extracted from linter configs, README, or conventions visible in the code. Include:>
- TypeScript strictness level
- Linter (ESLint or Biome)
- Test runner (Jest, Vitest, etc.)
- Any explicit rules mentioned in README or contributing guides

Rules:
- Only include information you actually found — do not fabricate
- Keep it concise (40-80 lines total)
- Do not include generic advice like "write tests" or "follow best practices"
- Focus on repo-specific information that would help someone work in this codebase
PROMPT_EOF
)"

    printf "  ${DIM}Generating for %s...${RESET}" "$repo"
    if claude -p "$prompt" --model haiku --dangerously-skip-permissions 2>/dev/null; then
      if [[ -f "$tmp_out" ]]; then
        mv "$tmp_out" "$dir/CLAUDE.md"
        printf "\r\033[K  ${GREEN}✔${RESET} %s\n" "$repo"
        generated=$((generated + 1))
      else
        printf "\r\033[K  ${YELLOW}▸${RESET} %s (no output)\n" "$repo"
        failed=$((failed + 1))
      fi
    else
      rm -f "$tmp_out"
      printf "\r\033[K  ${RED}✖${RESET} %s (failed)\n" "$repo"
      failed=$((failed + 1))
    fi
  done

  if [[ $generated -gt 0 ]]; then
    ok "Generated CLAUDE.md for ${generated} repo(s)${failed:+ (${failed} failed)}"
  elif [[ $failed -gt 0 ]]; then
    warn "Failed to generate CLAUDE.md for ${failed} repo(s)"
  fi
}

# ─── Run if standalone ──────────────────────────────────────────────────────

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  generate_missing_claude_md "$@"
fi
