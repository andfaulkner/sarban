---
name: my-jira-tickets
description: >
  Display your current Jira tickets sorted by status with clickable links.
  Use when the user wants to see their assigned tickets, check their workload,
  or find a specific ticket they're working on.
tools: Bash(scripts/my-jira-tickets.sh)
model: haiku
---

Run the script and display its output verbatim as markdown. Do not summarize or reformat.

```
./scripts/my-jira-tickets.sh
```

If the script fails with a missing JIRA_API_TOKEN error, tell the user to:
1. Create a token at https://id.atlassian.com/manage-profile/security/api-tokens
2. Add `JIRA_EMAIL` and `JIRA_API_TOKEN` to their `.env` file
