#!/usr/bin/env bash
# setup-coworkers.sh — Build or update .claude/coworkers-common.md
#
# Usage:
#   setup-coworkers.sh [OPTIONS]
#
# Options:
#   --overwrite          Overwrite existing file without prompting
#   --populate           Populate missing fields only (no overwrite prompt)
#   --data <file>        Read enrichment data from JSON file (highest priority)
#   --squad <name>       Squad handle (default: from .env)
#   --non-interactive    Skip all prompts, use defaults
#   -h, --help           Show this help
#
# Data JSON format:
#   {
#     "Jane Doe": {
#       "slack": "jane.doe",
#       "github": "janedoe",
#       "email": "jane.doe@example.com",
#       "jira_name": "Jane Doe",
#       "same_squad": "true"
#     }
#   }

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE="$(cd "$SCRIPT_DIR/../.." && pwd)"
ENV_FILE="${SB_ENV_FILE:-$WORKSPACE/.env}"
COWORKERS_FILE="$WORKSPACE/.claude/coworkers-common.md"
OLD_SQUAD_FILE="$WORKSPACE/.claude/squad-members.md"
TMP_DIR="${SB_TMP_DIR:-$WORKSPACE/tmp}"

BOLD='\033[1m'
DIM='\033[2m'
GREEN='\033[0;32m'
YELLOW='\033[0;33m'
RED='\033[0;31m'
CYAN='\033[0;36m'
RESET='\033[0m'

ok()   { echo -e "  ${GREEN}✓${RESET} $*" >&2; }
warn() { echo -e "  ${YELLOW}⚠${RESET} $*" >&2; }
err()  { echo -e "  ${RED}✗${RESET} $*" >&2; }
info() { echo -e "  ${CYAN}ℹ${RESET} $*" >&2; }

usage() {
    sed -n '2,/^$/s/^# \?//p' "$0"
}

# ── Parse arguments ──────────────────────────────────────────────────
MODE=""          # overwrite | populate | "" (interactive)
DATA_FILE=""
SQUAD_OVERRIDE=""
NON_INTERACTIVE=false

while [[ $# -gt 0 ]]; do
    case "$1" in
        --overwrite)        MODE="overwrite"; shift ;;
        --populate)         MODE="populate"; shift ;;
        --data)             DATA_FILE="$2"; shift 2 ;;
        --squad)            SQUAD_OVERRIDE="$2"; shift 2 ;;
        --non-interactive)  NON_INTERACTIVE=true; shift ;;
        -h|--help)          usage; exit 0 ;;
        *)                  err "Unknown option: $1"; usage; exit 1 ;;
    esac
done

# ── Dependency checks ────────────────────────────────────────────────
check_deps() {
    local missing=()
    command -v python3 &>/dev/null || missing+=("python3")
    command -v jq      &>/dev/null || missing+=("jq")
    if [[ ${#missing[@]} -gt 0 ]]; then
        err "Missing dependencies: ${missing[*]}"
        err "Install with: brew install ${missing[*]}"
        exit 1
    fi
    if ! command -v gh &>/dev/null; then
        warn "gh CLI not found — GitHub lookups will be skipped"
    fi
}

# ── Read squad name ──────────────────────────────────────────────────
get_squad_name() {
    if [[ -n "$SQUAD_OVERRIDE" ]]; then
        echo "$SQUAD_OVERRIDE"
        return
    fi
    if [[ -f "$ENV_FILE" ]]; then
        grep '^squad_name=' "$ENV_FILE" 2>/dev/null | cut -d= -f2- || true
    fi
}

# ── Parse coworkers-common.md (or squad-members.md) into JSON ────────
# Handles both old format ("- Name") and new format ("Name:\n  - Key: val")
parse_file_to_json() {
    local file="$1"
    python3 - "$file" <<'PYEOF'
import sys, re, json

data = {}
current = None
with open(sys.argv[1]) as f:
    for line in f:
        line = line.rstrip()
        if not line or line.startswith('#'):
            continue

        # New format: "- Name:" or "Name:" at start of line (ends with colon)
        m = re.match(r'^-?\s*([A-Za-z].+):$', line)
        if m:
            current = m.group(1).strip()
            data.setdefault(current, {})
            continue

        # Old format: "- Name" at start of line (not indented, no colon)
        m = re.match(r'^- ([^:]+)$', line)
        if m and not line.startswith('  '):
            current = m.group(1).strip()
            data.setdefault(current, {})
            continue

        # Enrichment field: "  - Key: value"
        if current:
            m = re.match(r'^\s+- ([^:]+):\s*(.*)', line)
            if m:
                key_raw, val = m.group(1).strip(), m.group(2).strip()
                key_map = {
                    'Slack': 'slack',
                    'Slack ID': 'slack_id',
                    'GitHub': 'github',
                    'Github': 'github',
                    'Email': 'email',
                    'Jira public name': 'jira_name',
                    'Same squad': 'same_squad',
                }
                key = key_map.get(key_raw, key_raw)
                data[current][key] = val
                continue

        # Bare name (no colon suffix, no dash prefix) — treat as new entry
        if re.match(r'^[A-Z]', line) and not line.startswith(' '):
            current = line.strip()
            data.setdefault(current, {})
            continue

print(json.dumps(data, ensure_ascii=False))
PYEOF
}

# ── Merge two JSON objects (data_file overrides existing) ────────────
merge_json() {
    local existing="$1"
    local override="$2"
    jq -s '
        .[0] as $base | .[1] as $over |
        ($base | keys) + ($over | keys) | unique | sort |
        reduce .[] as $name (
            {};
            . + {($name): (($base[$name] // {}) + ($over[$name] // {}))}
        )
    ' <(echo "$existing") <(echo "$override")
}

# ── GitHub username lookup via gh API ────────────────────────────────
lookup_github() {
    local name="$1"
    if ! command -v gh &>/dev/null; then
        echo ""
        return
    fi

    local encoded
    encoded=$(python3 -c "import urllib.parse,sys; print(urllib.parse.quote(sys.argv[1]))" "$name")

    # Narrow the search to GITHUB_ORG's members when it is configured in .env
    local org_filter="" org=""
    if [[ -f "$ENV_FILE" ]]; then
        org=$(grep '^GITHUB_ORG=' "$ENV_FILE" 2>/dev/null | cut -d= -f2- | tr -d "\"'" || true)
    fi
    [[ -n "$org" ]] && org_filter="+org:${org}"

    local login
    login=$(gh api "/search/users?q=${encoded}${org_filter}&per_page=3" \
        --jq '.items[0].login // empty' 2>/dev/null) || true

    echo "${login:-}"
}

# ── Derive defaults for missing fields ───────────────────────────────
derive_defaults() {
    local json="$1"
    local squad_name="$2"
    local tmp
    tmp=$(mktemp)
    echo "$json" > "$tmp"

    python3 - "$squad_name" "$tmp" <<'PYEOF'
import sys, json

with open(sys.argv[2]) as f:
    data = json.load(f)
squad_name = sys.argv[1]

for name, fields in data.items():
    if not fields.get('jira_name') or fields['jira_name'] in ('unknown', ''):
        fields['jira_name'] = name

    email = fields.get('email', '')
    if email and email not in ('unknown', '') and (not fields.get('slack') or fields['slack'] in ('unknown', '')):
        fields['slack'] = email.split('@')[0]

    if not fields.get('same_squad') or fields['same_squad'] in ('unknown', ''):
        fields['same_squad'] = 'false'

    for k in ('slack', 'slack_id', 'github', 'email', 'jira_name', 'same_squad'):
        if k not in fields or not fields[k]:
            fields[k] = 'unknown'

print(json.dumps(data, ensure_ascii=False))
PYEOF
    local rc=$?
    rm -f "$tmp"
    return $rc
}

# ── Write the formatted coworkers-common.md ──────────────────────────
write_coworkers_file() {
    local json="$1"
    local squad_name="$2"
    local outfile="$3"
    local tmp
    tmp=$(mktemp)
    echo "$json" > "$tmp"

    mkdir -p "$(dirname "$outfile")"

    python3 - "$squad_name" "$outfile" "$tmp" <<'PYEOF'
import sys, json

with open(sys.argv[3]) as f:
    data = json.load(f)
squad_name = sys.argv[1]
outfile = sys.argv[2]

with open(outfile, 'w') as f:
    f.write(f"# User squad: {squad_name}\n")
    f.write("# Edit freely to add/remove names. Rerun scripts/setup/setup-coworkers.sh --populate to repopulate based on the full given name\n")
    f.write("# The standup skill uses this list to decide who to name in updates.\n")
    f.write("# The post to channel skill uses it to select who to tag for tickets\n")
    f.write("\n")

    for name in sorted(data.keys()):
        p = data[name]
        f.write(f"- {name}:\n")
        f.write(f"  - Slack: {p.get('slack', 'unknown')}\n")
        f.write(f"  - Slack ID: {p.get('slack_id', 'unknown')}\n")
        f.write(f"  - GitHub: {p.get('github', 'unknown')}\n")
        f.write(f"  - Email: {p.get('email', 'unknown')}\n")
        f.write(f"  - Jira public name: {p.get('jira_name', name)}\n")
        f.write(f"  - Same squad: {p.get('same_squad', 'false')}\n")
        f.write("\n")

print(f"Wrote {len(data)} entries to {outfile}")
PYEOF
    local rc=$?
    rm -f "$tmp"
    return $rc
}

# ── GitHub enrichment pass ───────────────────────────────────────────
enrich_github() {
    local json="$1"
    local names
    names=$(echo "$json" | jq -r 'to_entries[] | select(.value.github == "unknown" or .value.github == "" or .value.github == null) | .key')

    if [[ -z "$names" ]] || ! command -v gh &>/dev/null; then
        echo "$json"
        return
    fi

    local result="$json"
    while IFS= read -r name; do
        [[ -z "$name" ]] && continue
        info "Looking up GitHub for: $name"
        local gh_user
        gh_user=$(lookup_github "$name")
        if [[ -n "$gh_user" ]]; then
            ok "Found GitHub: $name → $gh_user"
            result=$(echo "$result" | jq --arg name "$name" --arg val "$gh_user" '.[$name].github = $val')
        else
            warn "No GitHub match for: $name"
        fi
    done <<< "$names"

    echo "$result"
}

# ── Main ─────────────────────────────────────────────────────────────
main() {
    check_deps
    mkdir -p "$TMP_DIR" "$(dirname "$COWORKERS_FILE")"

    local squad_name
    squad_name=$(get_squad_name)
    if [[ -z "$squad_name" ]]; then
        squad_name="unknown-squad"
        warn "No squad_name found in .env — using '$squad_name'"
    fi

    echo "" >&2
    echo -e "${BOLD}Coworkers Setup${RESET}" >&2
    echo -e "${DIM}Builds .claude/coworkers-common.md with enriched contact data${RESET}" >&2
    echo "" >&2

    # ── File lifecycle ────────────────────────────────────────────────
    local existing_json="{}"
    local have_old=false
    local have_new=false

    [[ -f "$OLD_SQUAD_FILE" ]] && have_old=true
    [[ -f "$COWORKERS_FILE" ]] && have_new=true

    # Case: old file exists, new doesn't → auto-rename and populate
    if $have_old && ! $have_new; then
        info "Found squad-members.md — renaming to coworkers-common.md"
        mv "$OLD_SQUAD_FILE" "$COWORKERS_FILE"
        have_new=true
        MODE="populate"
        ok "Renamed squad-members.md → coworkers-common.md"
    fi

    # Case: new file exists → prompt for action
    if $have_new && [[ -z "$MODE" ]]; then
        local member_count
        member_count=$(grep -cE '^-?\s*[A-Za-z].*:$|^- [A-Za-z]' "$COWORKERS_FILE" 2>/dev/null || echo "0")
        info "Found existing coworkers-common.md ($member_count entries)"

        if $NON_INTERACTIVE; then
            MODE="populate"
        else
            echo -n "  Overwrite? [y/N] > " >&2
            read -r answer
            case "$answer" in
                [Yy]*)
                    MODE="overwrite"
                    ;;
                *)
                    echo -n "  Populate missing data? [Y/n] > " >&2
                    read -r answer2
                    case "$answer2" in
                        [Nn]*) ok "No changes made."; exit 0 ;;
                        *)     MODE="populate" ;;
                    esac
                    ;;
            esac
        fi
    fi

    # Case: nothing exists and no data file → prompt for names
    if ! $have_new && [[ -z "$DATA_FILE" ]]; then
        if $NON_INTERACTIVE; then
            err "No coworkers-common.md and no --data file provided."
            exit 1
        fi
        MODE="overwrite"
        echo "  Enter coworker names (one per line, empty line to finish):" >&2
        local tmpjson="{}"
        while true; do
            read -rp "  > " name
            [[ -z "$name" ]] && break
            tmpjson=$(echo "$tmpjson" | jq --arg n "$name" '. + {($n): {}}')
        done
        existing_json="$tmpjson"
    fi

    # ── Parse existing file ───────────────────────────────────────────
    if $have_new && [[ "$MODE" != "overwrite" || -f "$COWORKERS_FILE" ]]; then
        existing_json=$(parse_file_to_json "$COWORKERS_FILE")
    fi

    # For overwrite mode with existing file, keep the names but clear fields
    if [[ "$MODE" == "overwrite" ]] && $have_new; then
        existing_json=$(echo "$existing_json" | jq 'with_entries(.value = {})')
    fi

    # ── Merge with data file ─────────────────────────────────────────
    if [[ -n "$DATA_FILE" && -f "$DATA_FILE" ]]; then
        info "Merging data from: $DATA_FILE"
        local data_json
        data_json=$(cat "$DATA_FILE")
        existing_json=$(merge_json "$existing_json" "$data_json")
        ok "Merged data file"
    fi

    # ── Derive defaults ──────────────────────────────────────────────
    existing_json=$(derive_defaults "$existing_json" "$squad_name")

    # ── GitHub enrichment (for missing github fields) ────────────────
    existing_json=$(enrich_github "$existing_json")

    # ── Re-derive after GitHub enrichment ────────────────────────────
    existing_json=$(derive_defaults "$existing_json" "$squad_name")

    # ── Write output ─────────────────────────────────────────────────
    local summary
    summary=$(write_coworkers_file "$existing_json" "$squad_name" "$COWORKERS_FILE")
    ok "$summary"

    echo "" >&2
    local total unknown
    total=$(echo "$existing_json" | jq 'length')
    unknown=$(echo "$existing_json" | jq '[.[] | to_entries[] | select(.value == "unknown")] | length')
    if [[ "$unknown" -gt 0 ]]; then
        warn "$unknown unknown fields remaining — provide a --data file or edit manually"
    else
        ok "All fields populated for $total people"
    fi
}

main
