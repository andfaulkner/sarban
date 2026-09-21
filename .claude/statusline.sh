#!/bin/bash
input=$(cat)

# Extract fields
MODEL=$(echo "$input" | jq -r '.model.display_name' | sed 's/context/ctx/g; s/ (\(.*\))/: \1/g')
DIR=$(echo "$input" | jq -r '.workspace.current_dir')
PCT=$(echo "$input" | jq -r '.context_window.used_percentage // 0' | cut -d. -f1)
DURATION_MS=$(echo "$input" | jq -r '.cost.total_duration_ms // 0')
COST=$(echo "$input" | jq -r '.cost.total_cost_usd // 0')
LINES_ADDED=$(echo "$input" | jq -r '.cost.total_lines_added // 0')
LINES_REMOVED=$(echo "$input" | jq -r '.cost.total_lines_removed // 0')
RATE_5H=$(echo "$input" | jq -r '.rate_limits.five_hour.used_percentage // empty')
RATE_7D=$(echo "$input" | jq -r '.rate_limits.seven_day.used_percentage // empty')
EFFORT=$(echo "$input" | jq -r '.effort.level // empty')

# Colors
WHITE='\033[97m'
PURPLE='\033[35m'
CYAN='\033[36m'
GREEN='\033[32m'
YELLOW='\033[33m'
RED='\033[31m'
RESET='\033[0m'

# Directory: show last 2 path components (current + 1 parent)
IFS='/' read -ra PARTS <<< "$DIR"
NUM=${#PARTS[@]}
if [ "$NUM" -ge 2 ]; then
  SHORT_DIR="${PARTS[$((NUM-2))]}/${PARTS[$((NUM-1))]}"
else
  SHORT_DIR="${DIR##*/}"
fi

# Duration
MINS=$((DURATION_MS / 60000))
SECS=$(((DURATION_MS % 60000) / 1000))

# Cost
COST_FMT=$(printf '$%.2f' "$COST")

# Git branch + remote
BRANCH=""
REPO_LINK=""
cd "$DIR" 2>/dev/null && BRANCH=$(git branch --show-current 2>/dev/null)
REMOTE=$(git remote get-url origin 2>/dev/null | sed 's/git@github.com:/https:\/\/github.com\//' | sed 's/\.git$//')
if [ -n "$REMOTE" ]; then
  REPO_NAME=$(basename "$REMOTE")
  REPO_LINK=" | ${CYAN}\033]8;;${REMOTE}\a🔗 ${REPO_NAME}\033]8;;\a${RESET}"
fi

# Progress bar color
if [ "$PCT" -ge 90 ]; then BAR_COLOR="$RED"
elif [ "$PCT" -ge 70 ]; then BAR_COLOR="$YELLOW"
else BAR_COLOR="$GREEN"; fi

# Build progress bar (10 chars)
FILLED=$((PCT / 10))
EMPTY=$((10 - FILLED))
BAR=""
[ "$FILLED" -gt 0 ] && printf -v FILL "%${FILLED}s" && BAR="${FILL// /█}"
[ "$EMPTY" -gt 0 ] && printf -v PAD "%${EMPTY}s" && BAR="${BAR}${PAD// /░}"

# Lines changed
LINES_BLOCK=""
if [ "$LINES_ADDED" -gt 0 ] || [ "$LINES_REMOVED" -gt 0 ]; then
  LINES_BLOCK=" | ${GREEN}+${LINES_ADDED}${RESET}/${RED}-${LINES_REMOVED}${RESET}"
fi

# Rate limit usage (5h session + 7d weekly)
RATE_BLOCK=""
if [ -n "$RATE_5H" ]; then
  RATE_INT=$(printf '%.0f' "$RATE_5H")
  if [ "$RATE_INT" -ge 90 ]; then
    RATE_BLOCK=" | ${RED}[5h ${RATE_INT}%]${RESET}"
  elif [ "$RATE_INT" -ge 70 ]; then
    RATE_BLOCK=" | ${YELLOW}[5h ${RATE_INT}%]${RESET}"
  else
    RATE_BLOCK=" | ${GREEN}[5h ${RATE_INT}%]${RESET}"
  fi
fi
if [ -n "$RATE_7D" ]; then
  WEEK_INT=$(printf '%.0f' "$RATE_7D")
  if [ "$WEEK_INT" -ge 90 ]; then
    RATE_BLOCK="${RATE_BLOCK} ${RED}[7d ${WEEK_INT}%]${RESET}"
  elif [ "$WEEK_INT" -ge 70 ]; then
    RATE_BLOCK="${RATE_BLOCK} ${YELLOW}[7d ${WEEK_INT}%]${RESET}"
  else
    RATE_BLOCK="${RATE_BLOCK} ${GREEN}[7d ${WEEK_INT}%]${RESET}"
  fi
fi

# Effort level badge
EFFORT_BLOCK=""
if [ -n "$EFFORT" ]; then
  case "$EFFORT" in
    low)    EFFORT_BLOCK=" | ${GREEN}⚡ ${EFFORT}${RESET} |" ;;
    medium) EFFORT_BLOCK=" | ${YELLOW}⚡ ${EFFORT}${RESET} |" ;;
    high)   EFFORT_BLOCK=" | ${CYAN}⚡ ${EFFORT}${RESET} |" ;;
    xhigh)  EFFORT_BLOCK=" | ${PURPLE}⚡ ${EFFORT}${RESET} |" ;;
    max)    EFFORT_BLOCK=" | ${RED}⚡ ${EFFORT}${RESET} |" ;;
    *)      EFFORT_BLOCK=" | ⚡ ${EFFORT} |" ;;
  esac
fi

# Line 1: model + effort + folder + cost + clock
echo -e "${PURPLE}[${MODEL}]${RESET}${EFFORT_BLOCK} ${WHITE}📁 ${SHORT_DIR} | ${COST_FMT} | ⏱️  ${MINS}m ${SECS}s${RESET}"

# Line 2: progress bar + lines + branch + repo link + rate warning
if [ -n "$BRANCH" ]; then
  BRANCH_LINK="\033]8;;${REMOTE}/tree/${BRANCH}\a🌿 ${BRANCH}\033]8;;\a"
  printf '%b\n' "${BAR_COLOR}${BAR}${RESET} ${WHITE}${PCT}%${LINES_BLOCK} | ${BRANCH_LINK}${REPO_LINK}${RATE_BLOCK}${RESET}"
else
  printf '%b\n' "${BAR_COLOR}${BAR}${RESET} ${WHITE}${PCT}%${LINES_BLOCK}${REPO_LINK}${RATE_BLOCK}${RESET}"
fi

# Line 3: graft index status (nodes/edges, sync state, tokens saved, last indexed file).
# Graft's own statusline also prints "ctx NN%", which the meter above already covers, so
# that segment is stripped and the remaining "last: <file>" tail is folded onto one line.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GRAFT_SHIM="$(dirname "$SCRIPT_DIR")/scripts/graft/claude-hook.sh"
if [ -x "$GRAFT_SHIM" ] && command -v node >/dev/null 2>&1; then
  GRAFT_OUT=$(printf '%s' "$input" | "$GRAFT_SHIM" statusline 2>/dev/null)
  if [ -n "$GRAFT_OUT" ]; then
    # Drop the "ctx NN%" segment (with its trailing separator), fold line 2 into line 1.
    GRAFT_LINE=$(printf '%s' "$GRAFT_OUT" | perl -0777 -pe '
      s/\e\[38;5;251mctx \d+%\e\[0m(\e\[38;5;244m · \e\[0m)?//g;
      s/\n\e\[38;5;244m▸ \e\[0m(?=\S)/\e[38;5;244m · \e[0m/;
      s/\n\e\[38;5;244m▸ \e\[0m\s*$//;
    ')
    printf '%s\n' "$GRAFT_LINE"
  fi
fi
