#!/usr/bin/env bash
# shellcheck shell=bash
# =============================================================================
# _selection.sh — repo selection and integrating cloned repos (moved out of setup.sh)
#   Source-able only (setup.sh sources it at top level); not directly executable.
# =============================================================================

# shellcheck source=_defaults.sh
source "$(dirname "${BASH_SOURCE[0]}")/_defaults.sh"

# ─── Phase 5: Interactive selection ───────────────────────────────────────────

declare -a SELECTED_REPOS=()
declare -A PREVIOUS_SELECTED=()  # repos from existing local-repos.md

# Read previously selected repos from existing local-repos.md
load_previous_selections() {
  [[ ! -f "$OUTPUT_FILE" ]] && return

  # Parse the markdown table: lines starting with "| `dirname/`"
  while IFS= read -r line; do
    local dirname
    dirname=$(echo "$line" | sed -n 's/^| `\([^/]*\)\/`.*/\1/p')
    [[ -n "$dirname" ]] && PREVIOUS_SELECTED["$dirname"]=true
  done < "$OUTPUT_FILE"

  if [[ ${#PREVIOUS_SELECTED[@]} -gt 0 ]]; then
    info "Found ${#PREVIOUS_SELECTED[@]} previously selected repos in local-repos.md"
  fi
}

interactive_select() {
  local mode="${1:-interactive}"

  # Build candidate list: org repos that aren't backups
  declare -a candidates=()
  declare -A is_backup
  for b in "${BACKUP_DIRS[@]}"; do is_backup["$b"]=true; done

  for dirname in $(echo "${!DIR_REPO_NAME[@]}" | tr ' ' '\n' | sort); do
    [[ "${is_backup[$dirname]:-}" == true ]] && continue
    candidates+=("$dirname")
  done

  # SB_SETUP_SELECT=all or a comma list: take exactly these, in any mode, with
  # no selector (scripted runs and tests). A listed name must be discovered.
  if [[ -n "${SB_SETUP_SELECT:-}" ]]; then
    _select_from_list "$SB_SETUP_SELECT" candidates
    return
  fi

  # Determine defaults: use previous selections if available, otherwise
  # pre-select every discovered repo (the user chose what to put in the workspace)
  declare -A default_selected
  if [[ ${#PREVIOUS_SELECTED[@]} -gt 0 ]]; then
    for c in "${candidates[@]}"; do
      [[ "${PREVIOUS_SELECTED[$c]:-}" == true ]] && default_selected["$c"]=true
    done
  else
    for c in "${candidates[@]}"; do
      default_selected["$c"]=true
    done
  fi

  if [[ "$mode" == "defaults" ]]; then
    for c in "${candidates[@]}"; do
      [[ "${default_selected[$c]:-}" == true ]] && SELECTED_REPOS+=("$c")
    done
    ok "Using defaults: ${#SELECTED_REPOS[@]} repos selected"
    return
  fi

  if [[ "$mode" == "all" ]]; then
    SELECTED_REPOS=("${candidates[@]}")
    ok "Including all ${#SELECTED_REPOS[@]} repos"
    return
  fi

  # Nothing to choose from: an empty checkbox list would only wait for Enter.
  if [[ ${#candidates[@]} -eq 0 ]]; then
    info "No repos found to select yet"
    return
  fi

  # Extract descriptions for all candidates up front
  for c in "${candidates[@]}"; do
    DIR_DESCRIPTION["$c"]="$(extract_description "$c")"
  done

  # Use gum if available (native checkbox support), otherwise bash loop selector
  if command -v gum &>/dev/null; then
    select_with_gum candidates default_selected
  else
    select_with_bash candidates default_selected
  fi
}

# _select_from_list SPEC CANDIDATES_NAME — fill SELECTED_REPOS from
# SB_SETUP_SELECT's value: "all" takes every candidate; otherwise each name of
# the comma list that discovery recorded, in list order, once. An unknown name
# is warned about and skipped.
_select_from_list() {
  local spec="$1"
  local -n _sfl_candidates=$2
  if [[ "$spec" == all ]]; then
    SELECTED_REPOS=("${_sfl_candidates[@]}")
    ok "Including all ${#SELECTED_REPOS[@]} repos (SB_SETUP_SELECT=all)"
    return
  fi
  local -a names=()
  local name seen=","
  IFS=',' read -ra names <<< "$spec"
  for name in "${names[@]}"; do
    name="${name#"${name%%[![:space:]]*}"}"; name="${name%"${name##*[![:space:]]}"}"
    [[ -z "$name" || "$seen" == *",$name,"* ]] && continue
    seen+="$name,"
    if [[ -n "${DIR_PATH[$name]:-}" ]]; then
      SELECTED_REPOS+=("$name")
    else
      warn "Repo not found in any source: $name (skipping)"
    fi
  done
  ok "Selected ${#SELECTED_REPOS[@]} repos (SB_SETUP_SELECT)"
}

select_with_gum() {
  local -n _candidates=$1
  local -n _defaults=$2

  echo ""
  echo -e "${BOLD}Select repositories to include in local context:${RESET}"
  if [[ ${#PREVIOUS_SELECTED[@]} -gt 0 ]]; then
    echo -e "${DIM}(restored from previous run — space to toggle, enter to confirm)${RESET}"
  else
    echo -e "${DIM}(all discovered repos pre-selected — space to toggle, enter to confirm)${RESET}"
  fi
  echo ""

  local args=()
  local selected_args=()
  for c in "${_candidates[@]}"; do
    local label
    label=$(printf "%-35s %s" "$c" "${DIR_DESCRIPTION[$c]:0:80}")
    args+=("$label")
    [[ "${_defaults[$c]:-}" == true ]] && selected_args+=(--selected "$label")
  done

  local result
  result=$(printf '%s\n' "${args[@]}" | gum choose --no-limit "${selected_args[@]}") || true

  if [[ -z "$result" ]]; then
    warn "No repos selected, using defaults"
    for c in "${_candidates[@]}"; do
      [[ "${_defaults[$c]:-}" == true ]] && SELECTED_REPOS+=("$c")
    done
    return
  fi

  while IFS= read -r line; do
    SELECTED_REPOS+=("$(echo "$line" | awk '{print $1}')")
  done <<< "$result"
  ok "Selected ${#SELECTED_REPOS[@]} repos"
}

select_with_bash() {
  local -n _candidates=$1
  local -n _defaults=$2

  # Initialize toggle state from defaults
  declare -A toggled
  for c in "${_candidates[@]}"; do
    [[ "${_defaults[$c]:-}" == true ]] && toggled["$c"]=true
  done

  local cursor=0
  local num_items=${#_candidates[@]}
  local rendered=false

  # Header + blank + items + blank + footer = total lines to redraw
  # header: 2 lines, blank: 1, items: num_items, blank: 1, footer: 2
  local total_lines=$((num_items + 6))

  # Save terminal settings and switch to raw mode for single-keypress reading
  local saved_stty
  saved_stty=$(stty -g </dev/tty 2>/dev/null)

  tui_cleanup() {
    stty "$saved_stty" </dev/tty 2>/dev/null
    tput cnorm 2>/dev/null  # restore cursor
  }
  trap tui_cleanup EXIT INT TERM

  tput civis 2>/dev/null  # hide cursor

  render() {
    local selected_count=0
    for c in "${_candidates[@]}"; do
      [[ "${toggled[$c]:-}" == true ]] && selected_count=$((selected_count + 1))
    done

    # On re-render, move cursor up to overwrite previous output
    if [[ "$rendered" == true ]]; then
      printf '\033[%dA\r' "$total_lines"
    fi

    # Header (2 lines)
    printf '\033[K\033[1m%s\033[0m\n' "Select repositories to include in local context:"
    if [[ ${#PREVIOUS_SELECTED[@]} -gt 0 ]]; then
      printf '\033[K\033[2m%s\033[0m\n' "(restored from previous run)"
    else
      printf '\033[K\033[2m%s\033[0m\n' "(all discovered repos pre-selected)"
    fi
    printf '\033[K\n'

    # List items
    local i=0
    for c in "${_candidates[@]}"; do
      printf '\033[K'
      local check=" "
      [[ "${toggled[$c]:-}" == true ]] && check="x"
      local desc="${DIR_DESCRIPTION[$c]:0:55}"

      if [[ $i -eq $cursor ]]; then
        # Highlighted row: reverse video
        printf ' \033[7m [%s] %-35s %s \033[0m\n' "$check" "$c" "$desc"
      else
        printf '  [%s] %-35s \033[2m%s\033[0m\n' "$check" "$c" "$desc"
      fi
      i=$((i + 1))
    done

    # Footer
    printf '\033[K\n'
    printf '\033[K  \033[2m%d/%d selected\033[0m\n' "$selected_count" "$num_items"
    printf '\033[K  \033[2m↑↓ navigate · Space toggle · a all · n none · Enter confirm\033[0m\n'

    rendered=true
  }

  render

  # Main input loop — read raw keypresses from /dev/tty
  while true; do
    local key
    IFS= read -rsn1 key </dev/tty

    case "$key" in
      $'\x1b')  # Escape sequence (arrow keys send ESC [ A/B)
        local seq
        IFS= read -rsn2 -t 0.1 seq </dev/tty || true
        case "$seq" in
          '[A')  cursor=$(( (cursor - 1 + num_items) % num_items )) ;;  # Up
          '[B')  cursor=$(( (cursor + 1) % num_items )) ;;              # Down
        esac
        ;;
      ' ')  # Space — toggle highlighted item
        local target="${_candidates[$cursor]}"
        if [[ "${toggled[$target]:-}" == true ]]; then
          unset "toggled[$target]"
        else
          toggled["$target"]=true
        fi
        ;;
      a)  for c in "${_candidates[@]}"; do toggled["$c"]=true; done ;;
      n)  toggled=() ;;
      '')  # Enter — confirm
        break
        ;;
    esac

    render
  done

  # Restore terminal
  tui_cleanup
  trap - EXIT INT TERM
  echo ""

  # Collect final selections
  for c in "${_candidates[@]}"; do
    [[ "${toggled[$c]:-}" == true ]] && SELECTED_REPOS+=("$c")
  done
  ok "Selected ${#SELECTED_REPOS[@]} repos"
}

# ─── Phase 6: Prompt for custom repos ────────────────────────────────────────

prompt_custom_repos() {
  local mode="${1:-interactive}"
  [[ "$mode" != "interactive" ]] && return

  echo ""
  echo -e "${BOLD}Add custom directories?${RESET}"
  echo -e "${DIM}Enter directory names (relative to workspace) separated by spaces, or Enter to skip:${RESET}"
  echo -n "> "

  local input
  read -r input
  [[ -z "$input" ]] && return

  for dirname in $input; do
    if [[ -n "${DIR_PATH[$dirname]:-}" ]]; then
      SELECTED_REPOS+=("$dirname")
      ok "Added $dirname"
    else
      warn "Repo not found in any source: $dirname (skipping)"
    fi
  done
}

# ─── Integrate newly cloned repos into selections ───────────────────────────

integrate_cloned_repos() {
  [[ ${#NEWLY_CLONED_REPOS[@]} -eq 0 ]] && return

  info "Adding ${#NEWLY_CLONED_REPOS[@]} newly cloned repos to selections..."

  for repo in "${NEWLY_CLONED_REPOS[@]}"; do
    # Skip if already selected
    if printf '%s\n' "${SELECTED_REPOS[@]}" | grep -qx "$repo" 2>/dev/null; then
      continue
    fi

    # Discover metadata for the new repo (cloned into $WORKSPACE/repos/)
    local dir="$WORKSPACE/repos/$repo"
    DIR_PATH["$repo"]="$dir"
    local remote_url
    remote_url="$(git -C "$dir" remote get-url origin 2>/dev/null || echo "")"

    if [[ -n "$remote_url" && "$remote_url" == *"$GITHUB_HOST"* ]]; then
      local full_path
      full_path="$(parse_remote "$remote_url")"
      local owner="${full_path%%/*}"

      DIR_REMOTE["$repo"]="$full_path"
      DIR_REPO_NAME["$repo"]="${full_path##*/}"
      DIR_IS_GITHUB["$repo"]=true
      DIR_IS_ORG["$repo"]=$([[ -n "$ORG_NAME" && "${owner,,}" == "${ORG_NAME,,}" ]] && echo true || echo false)
    else
      DIR_REMOTE["$repo"]="${remote_url:-local only}"
      DIR_REPO_NAME["$repo"]="$repo"
      DIR_IS_GITHUB["$repo"]=false
      DIR_IS_ORG["$repo"]=false
    fi

    DIR_DESCRIPTION["$repo"]="$(extract_description "$repo")"
    SELECTED_REPOS+=("$repo")
  done

  ok "Selections now include ${#SELECTED_REPOS[@]} repos"
}
