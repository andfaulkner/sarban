#!/usr/bin/env bash
# post-pr-to-channel.sh — Post a PR link to a Slack channel with tagged reviewers
#
# Usage:
#   post-pr-to-channel.sh <PR_URL> [OPTIONS]
#
# Options:
#   --channel <name>     Slack channel name (default: first channel in SLACK_PR_CHANNELS)
#   --all                Tag everyone in coworkers-common.md
#   --no-open            Don't open Slack after copying
#   -h, --help           Show this help
#
# Examples:
#   post-pr-to-channel.sh https://github.com/my-org/my-backend/pull/123
#   post-pr-to-channel.sh https://github.com/my-org/my-frontend/pull/456 --all
#   post-pr-to-channel.sh https://github.com/my-org/my-frontend/pull/789 --channel my_team_channel
#
# Configuration (.env):
#   SLACK_WORKSPACE_URL  e.g. https://my-workspace.slack.com (needed to open the channel)
#   SLACK_PR_CHANNELS    comma-separated name|ID pairs, e.g. my_team|C0123456789,other|C0987654321
#                        The first entry is the default. A bare name (no |ID) also works.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE="$(cd "$SCRIPT_DIR/.." && pwd)"
COWORKERS_FILE="$WORKSPACE/.claude/coworkers-common.md"
SETUP_SCRIPT="$WORKSPACE/scripts/setup/setup-coworkers.sh"
ENV_FILE="$WORKSPACE/.env"

# Channel config comes from .env (SLACK_WORKSPACE_URL, SLACK_PR_CHANNELS)
env_value() {
    [[ -f "$ENV_FILE" ]] || return 0
    grep -E "^$1=" "$ENV_FILE" 2>/dev/null | tail -1 | cut -d= -f2- | sed -e "s/^['\"]//" -e "s/['\"]\$//" || true
}
SLACK_WORKSPACE_URL="$(env_value SLACK_WORKSPACE_URL)"
SLACK_WORKSPACE_URL="${SLACK_WORKSPACE_URL%/}"
IFS=',' read -r -a CHANNEL_ENTRIES <<< "$(env_value SLACK_PR_CHANNELS)"
CHANNEL_NAME=""
if [[ ${#CHANNEL_ENTRIES[@]} -gt 0 && -n "${CHANNEL_ENTRIES[0]}" ]]; then
    CHANNEL_NAME="${CHANNEL_ENTRIES[0]%%|*}"
fi

BOLD='\033[1m'
DIM='\033[2m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
RED='\033[0;31m'
CYAN='\033[0;36m'
RESET='\033[0m'

ok()   { echo -e "  ${GREEN}✓${RESET} $*"; }
warn() { echo -e "  ${YELLOW}⚠${RESET} $*"; }
err()  { echo -e "  ${RED}✗${RESET} $*" >&2; }
info() { echo -e "  ${CYAN}ℹ${RESET} $*"; }

usage() {
    sed -n '2,/^$/{s/^# \{0,1\}//;p;}' "$0"
}

# ── Parse arguments ──────────────────────────────────────────────────
PR_URL=""
TAG_ALL=false
NO_OPEN=false

while [[ $# -gt 0 ]]; do
    case "$1" in
        --channel)    CHANNEL_NAME="$2"; shift 2 ;;
        --all)        TAG_ALL=true; shift ;;
        --no-open)    NO_OPEN=true; shift ;;
        -h|--help)    usage; exit 0 ;;
        -*)           err "Unknown option: $1"; usage; exit 1 ;;
        *)
            if [[ -z "$PR_URL" ]]; then
                PR_URL="$1"
            else
                err "Unexpected argument: $1"
                exit 1
            fi
            shift
            ;;
    esac
done

if [[ -z "$PR_URL" ]]; then
    err "PR URL is required"
    echo ""
    usage
    exit 1
fi

# ── Resolve channel URL ─────────────────────────────────────────────
get_channel_url() {
    local name="$1"
    local base="${SLACK_WORKSPACE_URL:-https://app.slack.com}"
    local entry key id
    for entry in "${CHANNEL_ENTRIES[@]:-}"; do
        [[ -n "$entry" ]] || continue
        key="${entry%%|*}"
        id=""
        [[ "$entry" == *"|"* ]] && id="${entry##*|}"
        if [[ "$key" == "$name" && -n "$id" ]]; then
            echo "${base}/archives/${id}"
            return
        fi
    done
    echo "${base}/archives/${name}"
}

if [[ -z "$CHANNEL_NAME" ]]; then
    err "No Slack channel configured. Pass --channel <name> or set SLACK_PR_CHANNELS in .env"
    exit 1
fi
if [[ -z "$SLACK_WORKSPACE_URL" ]]; then
    warn "SLACK_WORKSPACE_URL is not set in .env — the channel link may not open"
fi
CHANNEL_URL=$(get_channel_url "$CHANNEL_NAME")

# ── Ensure coworkers-common.md exists and is in the right format ─────
ensure_coworkers_file() {
    if [[ ! -f "$COWORKERS_FILE" ]]; then
        warn "coworkers-common.md not found — generating..."
        if [[ -x "$SETUP_SCRIPT" ]]; then
            "$SETUP_SCRIPT"
        else
            err "Cannot find setup-coworkers.sh at $SETUP_SCRIPT"
            exit 1
        fi
    fi

    if ! grep -q '^# User squad:' "$COWORKERS_FILE"; then
        warn "coworkers-common.md format is outdated — populating..."
        "$SETUP_SCRIPT" --populate
    fi

    local has_enriched=false
    if grep -q '^\s*- Slack:' "$COWORKERS_FILE"; then
        has_enriched=true
    fi

    if ! $has_enriched; then
        warn "coworkers-common.md missing enrichment data — populating..."
        "$SETUP_SCRIPT" --populate
    fi
}

ensure_coworkers_file

# ── Read names and Slack usernames from coworkers file ───────────────
declare -a NAMES=()
declare -a SLACK_USERS=()

current_name=""
while IFS= read -r line; do
    [[ "$line" =~ ^# ]] && continue
    [[ -z "$line" ]] && continue

    if [[ "$line" =~ ^-?[[:space:]]*([A-Za-z].*):$ ]]; then
        current_name="${BASH_REMATCH[1]}"
        current_name="${current_name## }"
        NAMES+=("$current_name")
        SLACK_USERS+=("")
    elif [[ -n "$current_name" && "$line" =~ ^[[:space:]]*-[[:space:]]*Slack:[[:space:]]*(.*) ]]; then
        local_val="${BASH_REMATCH[1]}"
        SLACK_USERS[${#SLACK_USERS[@]}-1]="$local_val"
    fi
done < "$COWORKERS_FILE"

if [[ ${#NAMES[@]} -eq 0 ]]; then
    err "No people found in coworkers-common.md"
    exit 1
fi

# ── Get own name to exclude from tagging ─────────────────────────────
OWN_NAME=""
if [[ -f "$ENV_FILE" ]]; then
    OWN_NAME=$(grep '^full_name=' "$ENV_FILE" 2>/dev/null | cut -d= -f2- || true)
fi

# ── Select people ────────────────────────────────────────────────────
declare -a SELECTED_INDICES=()

if $TAG_ALL; then
    for i in "${!NAMES[@]}"; do
        if [[ "${NAMES[$i]}" != "$OWN_NAME" ]]; then
            SELECTED_INDICES+=("$i")
        fi
    done
else
    echo ""
    echo -e "${BOLD}Select people to tag for review${RESET}"
    echo -e "${DIM}Space-separated numbers, 'all' for everyone (except you), or 'q' to quit${RESET}"
    echo ""

    for i in "${!NAMES[@]}"; do
        marker=""
        if [[ "${NAMES[$i]}" == "$OWN_NAME" ]]; then
            marker=" ${DIM}(you)${RESET}"
        fi
        printf "  %2d) %s%b\n" $((i+1)) "${NAMES[$i]}" "$marker"
    done

    echo ""
    read -rp "  > " selection

    if [[ "$selection" == "q" ]]; then
        ok "Cancelled."
        exit 0
    fi

    if [[ "$selection" == "all" ]]; then
        for i in "${!NAMES[@]}"; do
            if [[ "${NAMES[$i]}" != "$OWN_NAME" ]]; then
                SELECTED_INDICES+=("$i")
            fi
        done
    else
        for num in $selection; do
            idx=$((num - 1))
            if [[ $idx -ge 0 && $idx -lt ${#NAMES[@]} ]]; then
                SELECTED_INDICES+=("$idx")
            else
                warn "Skipping invalid selection: $num"
            fi
        done
    fi
fi

if [[ ${#SELECTED_INDICES[@]} -eq 0 ]]; then
    err "No people selected"
    exit 1
fi

# ── Fetch PR details ────────────────────────────────────────────────
PR_TITLE=""
PR_REPO=""
if command -v gh &>/dev/null; then
    PR_TITLE=$(gh pr view "$PR_URL" --json title -q '.title' 2>/dev/null || true)
    PR_REPO=$(gh pr view "$PR_URL" --json headRepository -q '.headRepository.name' 2>/dev/null || true)
fi

# ── Build mention string ────────────────────────────────────────────
MENTIONS=""
TAGGED_NAMES=()
for idx in "${SELECTED_INDICES[@]}"; do
    slack_user="${SLACK_USERS[$idx]}"
    name="${NAMES[$idx]}"
    TAGGED_NAMES+=("$name")
    if [[ -n "$slack_user" && "$slack_user" != "unknown" ]]; then
        MENTIONS+="@${slack_user} "
    else
        MENTIONS+="@${name} "
    fi
done

# ── Compose message ─────────────────────────────────────────────────
MESSAGE=""
if [[ -n "$PR_TITLE" && -n "$PR_REPO" ]]; then
    MESSAGE="*${PR_TITLE}* (${PR_REPO})"
elif [[ -n "$PR_TITLE" ]]; then
    MESSAGE="*${PR_TITLE}*"
else
    MESSAGE="PR for review"
fi
MESSAGE+=$'\n'"${PR_URL}"
MESSAGE+=$'\n'"cc ${MENTIONS}"

# ── Copy to clipboard ───────────────────────────────────────────────
echo ""
echo -e "${BOLD}Message:${RESET}"
echo -e "${DIM}─────────────────────────────────────${RESET}"
echo "$MESSAGE"
echo -e "${DIM}─────────────────────────────────────${RESET}"
echo ""

if command -v pbcopy &>/dev/null; then
    echo -n "$MESSAGE" | pbcopy
    ok "Copied to clipboard"
elif command -v xclip &>/dev/null; then
    echo -n "$MESSAGE" | xclip -selection clipboard
    ok "Copied to clipboard"
else
    warn "No clipboard tool found — copy the message above manually"
fi

# ── Open Slack channel ──────────────────────────────────────────────
if ! $NO_OPEN; then
    info "Opening #${CHANNEL_NAME}..."
    if [[ "$(uname)" == "Darwin" ]]; then
        open "$CHANNEL_URL" 2>/dev/null || true
    elif command -v xdg-open &>/dev/null; then
        xdg-open "$CHANNEL_URL" 2>/dev/null || true
    fi
    echo ""
    info "Paste the message in #${CHANNEL_NAME} and send!"
else
    echo ""
    info "Post to #${CHANNEL_NAME}: ${CHANNEL_URL}"
fi

echo ""
ok "Tagged ${#TAGGED_NAMES[@]} people: $(IFS=', '; echo "${TAGGED_NAMES[*]}")"
