---
name: setup-squad
description: "Configure squad membership from Slack. Searches for @*-squad usergroups, lets you pick one, fetches members, and writes .claude/squad-members.md. Used by standup skills for developer tagging."
---

# Setup Squad

Fetch your squad's member list from Slack and write it to `.claude/squad-members.md` for use by the standup skills.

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

Search Slack for the selected usergroup and get its member list. Extract each member's display name.

### 3. Write .env and squad-members.md

Write `squad_name=<handle>` to `.env` (append if not present, replace if already there).

Write `.claude/squad-members.md` with format:
```markdown
# Squad Members: <handle>
# Edit freely to add/remove names.
# The standup skill uses this list to decide who to name in updates.

- Alice Smith
- Bob Jones
- Carol Chen
```

### 4. Confirm

Report how many members were written and remind the user they can edit the file to add or remove names.

## Error handling

- If Slack MCP is unavailable, tell the user to run `scripts/setup/setup-squad.sh` from the terminal for manual entry.
- If the search returns no `*-squad` groups, ask the user to type a squad handle directly and attempt to look up that specific group.
- If member lookup fails for a specific group, write the header with the squad name and tell the user to add members manually.
