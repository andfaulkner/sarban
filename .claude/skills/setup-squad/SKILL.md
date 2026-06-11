---
name: setup-squad
description: "Configure squad membership from Slack. Searches for @*-squad usergroups, lets you pick one, fetches members, and writes .claude/coworkers-common.md. Used by standup and post-to-channel skills."
---

# Setup Squad

Fetch your squad's member list from Slack and write it to `.claude/coworkers-common.md` for use by the standup and post-to-channel skills.

## Steps

### 1. Search Slack for squad usergroups

Use `mcp__slack__slack_search_users` (or the equivalent Slack MCP search tool) to find all Slack usergroups whose handle matches `*-squad`. Filter to groups with more than 1 member.

Present the results as a numbered list:
```
1) payments-squad (8 members)
2) folio-squad (6 members)
3) frontend-platform-squad (5 members)
...
```

Ask the user to pick one by number, or type a handle directly.

### 2. Fetch members of the selected group

Search Slack for the selected usergroup and get its member list. For each member, collect:
- Display name (full name)
- Slack username
- Email address

### 3. Build enrichment data and run the script

Write a JSON data file to `tmp/coworkers-data.json` with the format:
```json
{
  "Andrew Faulkner": {
    "slack": "andrew.faulkner",
    "github": "",
    "email": "andrew.faulkner@cloudbeds.com",
    "jira_name": "Andrew Faulkner",
    "same_squad": "true"
  }
}
```

Then run:
```bash
scripts/setup/setup-coworkers.sh --overwrite --data tmp/coworkers-data.json --squad <handle>
```

The script will fill in GitHub usernames via `gh api` and write the formatted `.claude/coworkers-common.md`.

### 4. Write squad name to .env

Write `squad_name=<handle>` to `.env` (append if not present, replace if already there).

### 5. Confirm

Report how many members were written and remind the user they can edit the file or rerun `scripts/setup/setup-coworkers.sh --populate` to fill missing fields.

## Error handling

- If Slack MCP is unavailable, tell the user to run `scripts/setup/setup-coworkers.sh` from the terminal for manual entry.
- If the search returns no `*-squad` groups, ask the user to type a squad handle directly and attempt to look up that specific group.
- If member lookup fails for a specific group, write the header with the squad name and tell the user to add members manually.
