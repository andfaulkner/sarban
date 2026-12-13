#!/usr/bin/env bash
# =============================================================================
# setup-clone-repos.sh — Browse the configured GitHub org/user's repos and clone
# the ones you pick into repos/.
#
# The org/user comes from GITHUB_ORG in .env (asked for by ./sb setup).
# Can be sourced by setup.sh (inherits its variables) or run standalone.
# =============================================================================

# ─── Bootstrap when run directly ─────────────────────────────────────────────

if [[ -z "${WORKSPACE:-}" ]]; then
  set -euo pipefail

  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  WORKSPACE="$(dirname "$(dirname "$SCRIPT_DIR")")"
  ORG_NAME=""

  # Colors (disabled if not a terminal)
  if [[ -t 1 ]]; then
    BOLD='\033[1m' DIM='\033[2m' GREEN='\033[32m' YELLOW='\033[33m'
    CYAN='\033[36m' RED='\033[31m' RESET='\033[0m'
  else
    BOLD='' DIM='' GREEN='' YELLOW='' CYAN='' RED='' RESET=''
  fi

  info()  { echo -e "${CYAN}▸${RESET} $*"; }
  warn()  { echo -e "${YELLOW}▸${RESET} $*"; }
  error() { echo -e "${RED}✖${RESET} $*" >&2; }
  ok()    { echo -e "${GREEN}✔${RESET} $*"; }

  # Check gh CLI availability
  if command -v gh &>/dev/null && gh auth status &>/dev/null 2>&1; then
    GH_AVAILABLE=true
  else
    GH_AVAILABLE=false
  fi

  # Repos excluded from all lists (must match setup.sh)
  EXCLUDED_REPOS=("sarban")

  # Shared helpers: env_get/env_set, resolve_github_org, load_org_repo_list
  source "$SCRIPT_DIR/_env-utils.sh"
  source "$SCRIPT_DIR/_github-utils.sh"
  resolve_github_org interactive

  _CLONE_REPOS_STANDALONE="${_CLONE_REPOS_STANDALONE-true}"
fi

# shellcheck source=_defaults.sh
source "$(dirname "${BASH_SOURCE[0]}")/_defaults.sh"

# ─── Tracking array for newly cloned repos ──────────────────────────────────

declare -a NEWLY_CLONED_REPOS=()

# ─── Additional repo browser ────────────────────────────────────────────────

declare -a CLONE_SELECTIONS=()

clone_additional_repos() {
  # Disable errexit — the TUI is full of [[ ]] && action patterns that return
  # nonzero on the false branch, causing silent death under set -e
  local _prev_opts; _prev_opts=$(set +o); set +e

  local mode="${1:-interactive}"

  # SB_SETUP_CLONE: clone exactly the listed repos of the org, in any mode,
  # with no browser and without the gh checks (scripted runs and tests)
  if [[ -n "${SB_SETUP_CLONE:-}" ]]; then
    _clone_named_repos "$SB_SETUP_CLONE"
    eval "$_prev_opts"
    return
  fi

  if [[ "$mode" != "interactive" ]]; then
    eval "$_prev_opts"
    return
  fi

  # When REPO_SOURCES excludes 'repos', the user discovers repos elsewhere on
  # disk; cloning into ./repos/ would create a half-managed split
  if [[ ",${REPO_SOURCES:-repos}," != *",repos,"* ]]; then
    info "Skipping repo browser (REPO_SOURCES=${REPO_SOURCES:-repos} excludes 'repos')"
    eval "$_prev_opts"
    return
  fi

  if [[ "$GH_AVAILABLE" != true ]]; then
    warn "gh CLI not available — skipping repo browser"
    eval "$_prev_opts"
    return
  fi

  if [[ -z "${ORG_NAME:-}" ]]; then
    warn "GITHUB_ORG is not set — skipping repo browser (set it in .env or re-run ${SB_SETUP_CMD})"
    eval "$_prev_opts"
    return
  fi

  echo ""
  echo -e "${BOLD}Clone Repositories${RESET}"
  echo -n "  Browse and clone repos from ${ORG_NAME}? [y/N] > "
  local answer
  read -r answer
  case "$answer" in
    [Yy]*) ;;
    *) eval "$_prev_opts"; return ;;
  esac

  # Load org repo list (uses shared cache from setup.sh, or fetches standalone)
  load_org_repo_list
  if [[ "$REPO_CACHE_LOADED" != true ]] || [[ ! -f "$REPO_CACHE_FILE" ]]; then
    warn "No repo list available for ${ORG_NAME} — skipping repo browser"
    eval "$_prev_opts"
    return
  fi
  local repo_data
  repo_data=$(<"$REPO_CACHE_FILE")

  # Get repos already present locally
  declare -A existing_repos
  for dir in "$WORKSPACE"/repos/*/; do
    [[ -d "$dir" ]] && existing_repos["$(basename "$dir")"]=true
  done

  # Build available repos list (exclude already-present ones)
  declare -a all_repo_names=()
  declare -A repo_pushed_at=()

  # Repos excluded from all lists
  local -a _excluded_repos=("${EXCLUDED_REPOS[@]:-}")
  declare -A _excluded_map
  for ex in "${_excluded_repos[@]}"; do _excluded_map["$ex"]=true; done

  while IFS=$'\t' read -r name pushed_at; do
    [[ -z "$name" ]] && continue
    [[ "${existing_repos[$name]:-}" == true ]] && continue
    [[ "${_excluded_map[$name]:-}" == true ]] && continue
    all_repo_names+=("$name")
    repo_pushed_at["$name"]="$pushed_at"
  done <<< "$repo_data"

  if [[ ${#all_repo_names[@]} -eq 0 ]]; then
    ok "No more repos available to clone from ${ORG_NAME}"
    eval "$_prev_opts"
    return
  fi

  # Build "recent" order (the API returns repos by most recently pushed)
  declare -a recent_order=("${all_repo_names[@]}")

  # Build "alpha" order
  declare -a alpha_order=()
  while IFS= read -r name; do
    alpha_order+=("$name")
  done < <(printf '%s\n' "${all_repo_names[@]}" | sort)

  # Launch interactive browser
  CLONE_SELECTIONS=()
  _repo_browser_tui recent_order alpha_order repo_pushed_at

  if [[ ${#CLONE_SELECTIONS[@]} -eq 0 ]]; then
    info "No repos selected"
    eval "$_prev_opts"
    return
  fi

  info "Cloning ${#CLONE_SELECTIONS[@]} repos from ${ORG_NAME}..."
  local cloned=0 failed=0
  for repo in "${CLONE_SELECTIONS[@]}"; do
    if _clone_one "$repo" "$(clone_url_for "$repo")"; then
      cloned=$((cloned + 1))
    else
      failed=$((failed + 1))
    fi
  done

  if [[ $failed -gt 0 ]]; then
    ok "Cloned ${cloned} repos (${failed} failed)"
  else
    ok "Cloned ${cloned} repos"
  fi

  eval "$_prev_opts"
}

# ─── Cloning ────────────────────────────────────────────────────────────────

# clone_url_for REPO — the clone URL of REPO in ORG_NAME: SB_CLONE_URL_TEMPLATE
# (default git@{host}:{org}/{repo}.git) with {host}, {org} and {repo} replaced.
clone_url_for() {
  local repo="$1" url="${SB_CLONE_URL_TEMPLATE:-$SB_CLONE_URL_TEMPLATE_DEFAULT}"
  url="${url//"{host}"/"${GITHUB_HOST:-github.com}"}"
  url="${url//"{org}"/"${ORG_NAME:-}"}"
  url="${url//"{repo}"/"$repo"}"
  printf '%s\n' "$url"
}

# _clone_one NAME URL — clone URL into $WORKSPACE/repos/NAME, print one status
# line, and add NAME to NEWLY_CLONED_REPOS on success. Returns 1 on failure.
_clone_one() {
  local repo="$1" url="$2" clone_err=""
  printf "  ${DIM}Cloning %s...${RESET}" "$repo"
  mkdir -p "$WORKSPACE/repos"
  if clone_err=$(git clone --quiet "$url" "$WORKSPACE/repos/$repo" 2>&1); then
    printf "\r\033[K  ${GREEN}✔${RESET} %s\n" "$repo"
    NEWLY_CLONED_REPOS+=("$repo")
    return 0
  fi
  printf "\r\033[K  ${RED}✖${RESET} %s (failed)\n" "$repo"
  if [[ -n "$clone_err" ]]; then printf "      ${DIM}%s${RESET}\n" "$clone_err"; fi
  return 1
}

# _clone_named_repos LIST — clone each repo of the comma list LIST from ORG_NAME
# (URL from clone_url_for). Skips excluded names and repos already in repos/.
_clone_named_repos() {
  local -a names=()
  local name ex skip url_tmpl="${SB_CLONE_URL_TEMPLATE:-$SB_CLONE_URL_TEMPLATE_DEFAULT}"
  local cloned=0 failed=0
  if [[ "$url_tmpl" == *"{org}"* && -z "${ORG_NAME:-}" ]]; then
    warn "GITHUB_ORG is not set — cannot clone ${1} (set it in .env or re-run ${SB_SETUP_CMD})"
    return 0
  fi
  IFS=',' read -ra names <<< "$1"
  for name in "${names[@]}"; do
    name="${name#"${name%%[![:space:]]*}"}"; name="${name%"${name##*[![:space:]]}"}"
    [[ -z "$name" ]] && continue
    skip=false
    for ex in "${EXCLUDED_REPOS[@]:-}"; do [[ "$name" == "$ex" ]] && skip=true; done
    if [[ "$skip" == true ]]; then
      warn "Not cloning $name (excluded)"
      continue
    fi
    if [[ -e "$WORKSPACE/repos/$name" ]]; then
      info "$name is already in repos/ (not cloning)"
      continue
    fi
    if _clone_one "$name" "$(clone_url_for "$name")"; then
      cloned=$((cloned + 1))
    else
      failed=$((failed + 1))
    fi
  done
  if [[ $failed -gt 0 ]]; then
    ok "Cloned ${cloned} repos (${failed} failed)"
  elif [[ $cloned -gt 0 ]]; then
    ok "Cloned ${cloned} repos"
  fi
}

# clone_repo_urls URL… — clone each git URL into $WORKSPACE/repos/<name>, the
# name being the URL's last part without .git. A name already in repos/ is
# skipped. Each clone is added to NEWLY_CLONED_REPOS. Returns 0 even when a
# clone fails (the failure is printed).
clone_repo_urls() {
  local url name cloned=0 failed=0
  for url in "$@"; do
    [[ -z "$url" ]] && continue
    name="${url%/}"; name="${name##*/}"; name="${name##*:}"; name="${name%.git}"
    if [[ -z "$name" || "$name" == . || "$name" == .. ]]; then
      warn "Cannot tell the repo name from $url (skipping)"
      continue
    fi
    if [[ -e "$WORKSPACE/repos/$name" ]]; then
      info "$name is already in repos/ (not cloning $url)"
      continue
    fi
    if _clone_one "$name" "$url"; then
      cloned=$((cloned + 1))
    else
      failed=$((failed + 1))
    fi
  done
  if [[ $failed -gt 0 ]]; then
    ok "Cloned ${cloned} repos (${failed} failed)"
  elif [[ $cloned -gt 0 ]]; then
    ok "Cloned ${cloned} repos"
  fi
  return 0
}

# ─── Helpers ─────────────────────────────────────────────────────────────────

# Format ISO 8601 date as relative time (e.g., "3d ago")
_format_relative_time() {
  local iso_date="$1"
  [[ -z "$iso_date" || "$iso_date" == "null" ]] && { echo ""; return; }

  local epoch_pushed epoch_now diff
  epoch_pushed=$(date -jf "%Y-%m-%dT%H:%M:%SZ" "$iso_date" "+%s" 2>/dev/null || echo 0)
  epoch_now=$(date "+%s")
  diff=$(( epoch_now - epoch_pushed ))

  if [[ $diff -lt 60 ]]; then
    echo "just now"
  elif [[ $diff -lt 3600 ]]; then
    echo "$((diff / 60))m ago"
  elif [[ $diff -lt 86400 ]]; then
    echo "$((diff / 3600))h ago"
  elif [[ $diff -lt 604800 ]]; then
    echo "$((diff / 86400))d ago"
  elif [[ $diff -lt 2592000 ]]; then
    echo "$((diff / 604800))w ago"
  else
    echo "$((diff / 2592000))mo ago"
  fi
}

# ─── Interactive repo browser TUI ───────────────────────────────────────────

_repo_browser_tui() {
  local -n _recent_ref=$1
  local -n _alpha_ref=$2
  local -n _pushed_at_ref=$3

  local focus="list"        # "search" or "list"
  local search_text=""
  local sort_mode="recent"  # "recent" or "alpha"
  local cursor=0
  local page_offset=0
  local page_size=15
  local rendered=false
  declare -A toggled=()
  declare -a visible=()

  _compute_visible() {
    visible=()
    local -n _source_ref
    if [[ "$sort_mode" == "recent" ]]; then
      _source_ref=_recent_ref
    else
      _source_ref=_alpha_ref
    fi

    for name in "${_source_ref[@]}"; do
      if [[ -n "$search_text" ]]; then
        local lower_name="${name,,}"
        local lower_search="${search_text,,}"
        [[ "$lower_name" != *"$lower_search"* ]] && continue
      fi
      visible+=("$name")
    done
  }

  _compute_visible

  local saved_stty
  saved_stty=$(stty -g </dev/tty 2>/dev/null)

  _browser_cleanup() {
    stty "$saved_stty" </dev/tty 2>/dev/null
    tput cnorm 2>/dev/null
  }
  trap _browser_cleanup EXIT INT TERM

  tput civis 2>/dev/null

  # Fixed layout height: 5 header lines + page_size item slots + 3 footer lines
  local total_lines=$((page_size + 8))

  _render_browser() {
    local num_visible=${#visible[@]}
    local total_pages=$(( (num_visible + page_size - 1) / page_size ))
    [[ $total_pages -eq 0 ]] && total_pages=1
    local current_page=$(( page_offset / page_size + 1 ))

    local selected_count=0
    for name in "${!toggled[@]}"; do
      [[ "${toggled[$name]}" == true ]] && selected_count=$((selected_count + 1))
    done

    # Move up to overwrite previous render
    if [[ "$rendered" == true ]]; then
      printf '\033[%dA\r' "$total_lines"
    fi

    # Header (3 lines)
    printf '\033[K\033[1m%s\033[0m\n' "Clone repositories from ${ORG_NAME}:"
    local sort_label
    [[ "$sort_mode" == "recent" ]] && sort_label="recently pushed" || sort_label="alphabetical"
    printf '\033[K  \033[2mSort: %s · %d repos available\033[0m\n' "$sort_label" "$num_visible"
    printf '\033[K\n'

    # Search box (1 line + blank = 2 lines)
    if [[ "$focus" == "search" ]]; then
      printf '\033[K  \033[7m Search: %s▏ \033[0m\n' "$search_text"
    else
      if [[ -n "$search_text" ]]; then
        printf '\033[K  \033[2m Search: %s\033[0m\n' "$search_text"
      else
        printf '\033[K  \033[2m Search: (Tab to filter)\033[0m\n'
      fi
    fi
    printf '\033[K\n'

    # Item slots (fixed: page_size lines, always)
    local i=0
    while [[ $i -lt $page_size ]]; do
      printf '\033[K'
      local idx=$((page_offset + i))
      if [[ $idx -lt $num_visible ]]; then
        local name="${visible[$idx]}"
        local check=" "
        [[ "${toggled[$name]:-}" == true ]] && check="x"

        local time_str=""
        if [[ -n "${_pushed_at_ref[$name]:-}" ]]; then
          time_str=$(_format_relative_time "${_pushed_at_ref[$name]}")
        fi

        if [[ "$focus" == "list" && $i -eq $cursor ]]; then
          printf ' \033[7m [%s] %-40s %8s \033[0m\n' "$check" "$name" "$time_str"
        else
          printf '  [%s] %-40s \033[2m%8s\033[0m\n' "$check" "$name" "$time_str"
        fi
      else
        printf '\n'
      fi
      i=$((i + 1))
    done

    # Footer (3 lines)
    printf '\033[K\n'
    printf '\033[K  \033[2m%d selected · Page %d/%d\033[0m\n' "$selected_count" "$current_page" "$total_pages"
    printf '\033[K  \033[2mTab focus · ↑↓ nav · Space toggle · Ctrl-T sort · Ctrl-F/B page · Enter confirm\033[0m\n'

    rendered=true
  }

  _render_browser

  # Main input loop
  while true; do
    local key
    IFS= read -rsn1 key </dev/tty

    local num_visible=${#visible[@]}
    local page_items=$((num_visible - page_offset))
    [[ $page_items -gt $page_size ]] && page_items=$page_size
    [[ $page_items -lt 0 ]] && page_items=0

    case "$key" in
      $'\x09')  # Tab — switch focus
        if [[ "$focus" == "search" ]]; then
          focus="list"
          cursor=0
        else
          focus="search"
        fi
        ;;
      $'\x14')  # Ctrl-T — toggle sort mode
        if [[ "$sort_mode" == "recent" ]]; then
          sort_mode="alpha"
        else
          sort_mode="recent"
        fi
        page_offset=0
        cursor=0
        _compute_visible
        ;;
      $'\x06')  # Ctrl-F — page forward
        if [[ $((page_offset + page_size)) -lt $num_visible ]]; then
          page_offset=$((page_offset + page_size))
          cursor=0
        fi
        ;;
      $'\x02')  # Ctrl-B — page back
        if [[ $page_offset -gt 0 ]]; then
          page_offset=$((page_offset - page_size))
          [[ $page_offset -lt 0 ]] && page_offset=0
          cursor=0
        fi
        ;;
      $'\x1b')  # Escape sequence (arrow keys, PgUp/PgDn)
        local seq="" c
        IFS= read -rsn1 -t 0.1 c </dev/tty || true
        seq+="$c"
        if [[ "$c" == "[" ]]; then
          IFS= read -rsn1 -t 0.1 c </dev/tty || true
          seq+="$c"
          # Digit means extended sequence (e.g., [5~ for PgUp) — read the tilde
          if [[ "$c" =~ [0-9] ]]; then
            IFS= read -rsn1 -t 0.1 c </dev/tty || true
            seq+="$c"
          fi
        fi
        case "$seq" in
          '[A')  # Up
            if [[ "$focus" == "list" ]]; then
              if [[ $cursor -gt 0 ]]; then
                cursor=$((cursor - 1))
              elif [[ $page_offset -gt 0 ]]; then
                page_offset=$((page_offset - page_size))
                [[ $page_offset -lt 0 ]] && page_offset=0
                cursor=$((page_size - 1))
              fi
            fi
            ;;
          '[B')  # Down
            if [[ "$focus" == "list" ]]; then
              if [[ $cursor -lt $((page_items - 1)) ]]; then
                cursor=$((cursor + 1))
              elif [[ $((page_offset + page_size)) -lt $num_visible ]]; then
                page_offset=$((page_offset + page_size))
                cursor=0
              fi
            fi
            ;;
          '[5~')  # PgUp
            if [[ $page_offset -gt 0 ]]; then
              page_offset=$((page_offset - page_size))
              [[ $page_offset -lt 0 ]] && page_offset=0
              cursor=0
            fi
            ;;
          '[6~')  # PgDn
            if [[ $((page_offset + page_size)) -lt $num_visible ]]; then
              page_offset=$((page_offset + page_size))
              cursor=0
            fi
            ;;
        esac
        ;;
      ' ')  # Space — toggle (list) or literal space (search)
        if [[ "$focus" == "list" && $page_items -gt 0 ]]; then
          local idx=$((page_offset + cursor))
          if [[ $idx -lt $num_visible ]]; then
            local target="${visible[$idx]}"
            if [[ "${toggled[$target]:-}" == true ]]; then
              unset "toggled[$target]"
            else
              toggled["$target"]=true
            fi
          fi
        elif [[ "$focus" == "search" ]]; then
          search_text+=" "
          page_offset=0
          cursor=0
          _compute_visible
        fi
        ;;
      '')  # Enter — confirm
        break
        ;;
      $'\x7f')  # Backspace
        if [[ "$focus" == "search" && -n "$search_text" ]]; then
          search_text="${search_text%?}"
          page_offset=0
          cursor=0
          _compute_visible
        fi
        ;;
      *)  # Regular character — append to search if focused
        if [[ "$focus" == "search" ]]; then
          search_text+="$key"
          page_offset=0
          cursor=0
          _compute_visible
        fi
        ;;
    esac

    # Clamp cursor to visible range after state changes
    local new_page_items=$((${#visible[@]} - page_offset))
    [[ $new_page_items -gt $page_size ]] && new_page_items=$page_size
    [[ $new_page_items -lt 0 ]] && new_page_items=0
    if [[ $new_page_items -eq 0 ]]; then
      cursor=0
    elif [[ $cursor -ge $new_page_items ]]; then
      cursor=$((new_page_items - 1))
    fi

    _render_browser
  done

  # Restore terminal
  _browser_cleanup
  trap - EXIT INT TERM
  echo ""

  # Collect selections into global array
  CLONE_SELECTIONS=()
  for name in "${_recent_ref[@]}"; do
    [[ "${toggled[$name]:-}" == true ]] && CLONE_SELECTIONS+=("$name")
  done
}

# ─── Standalone entry point ─────────────────────────────────────────────────

if [[ "${_CLONE_REPOS_STANDALONE:-}" == true ]]; then
  clone_additional_repos "interactive"
fi
