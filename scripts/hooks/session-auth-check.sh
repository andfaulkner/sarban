#!/usr/bin/env bash
# SessionStart hook: verify external auth (GitHub, Jira) before work begins,
# so runs don't derail mid-investigation on expired tokens. Probes run in
# parallel with hard 3s timeouts. Slack/Unblocked/Atlassian claude.ai MCP
# connectors use OAuth held by the harness and cannot be probed from shell;
# the injected context says how to handle their failures instead.
# Always exits 0 — never blocks session start.

set -uo pipefail

ROOT="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"

gh_check() {
    local token
    if ! token="$(gh auth token 2>/dev/null)" || [[ -z "$token" ]]; then
        echo "GitHub: NO TOKEN (run: gh auth login)"
        return
    fi
    if curl -sf --max-time 3 -o /dev/null \
        -H "Authorization: token $token" https://api.github.com/user; then
        echo "GitHub: ok"
    else
        echo "GitHub: token INVALID or network unreachable (run: gh auth status)"
    fi
}

jira_check() {
    local email token domain
    email="$(grep -E '^JIRA_EMAIL=' "$ROOT/.env" 2>/dev/null | head -1 | cut -d= -f2-)"
    token="$(grep -E '^JIRA_API_TOKEN=' "$ROOT/.env" 2>/dev/null | head -1 | cut -d= -f2-)"
    if [[ -z "$email" || -z "$token" ]]; then
        echo "Jira REST (.env): no credentials configured"
        return
    fi
    domain="${JIRA_DOMAIN:-$(grep -E '^JIRA_DOMAIN=' "$ROOT/.env" 2>/dev/null | tail -1 | cut -d= -f2- | tr -d "\"'")}"
    domain="${domain#https://}"; domain="${domain%/}"; domain="${domain:-your-org.atlassian.net}"
    if curl -sf --max-time 3 -o /dev/null -u "$email:$token" \
        "https://$domain/rest/api/3/myself"; then
        echo "Jira REST (.env token): ok"
    else
        echo "Jira REST (.env token): INVALID/EXPIRED — regenerate at id.atlassian.com > API tokens"
    fi
}

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

gh_check >"$tmp/gh" 2>/dev/null &
jira_check >"$tmp/jira" 2>/dev/null &
wait

ctx="Auth status at session start: $(cat "$tmp/gh"); $(cat "$tmp/jira"). Slack/Unblocked/Atlassian claude.ai MCP connectors are OAuth-managed by the harness and not shell-verifiable — if one fails with an auth error, do NOT retry alternate broken routes; tell the user to reconnect via /mcp or paste the content."

jq -n --arg ctx "$ctx" \
    '{hookSpecificOutput: {hookEventName: "SessionStart", additionalContext: $ctx}}'

exit 0
