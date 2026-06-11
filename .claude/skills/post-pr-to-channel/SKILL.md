---
name: post-pr-to-channel
description: >
  Post a PAYM PR review request to #payments_devs by automating the Slack
  workflow form via Chrome. Collects PR URL, reviewers, additional info,
  and early feedback, then fills and submits the workflow form in Slack.
when_to_use: >
  post PR to Slack, share PR with team, send PR to payments_devs,
  tag reviewers, post PR for review, share PR link, PR review request
argument-hint: "<PR_URL>"
allowed-tools: Bash Read mcp__claude-in-chrome__tabs_context_mcp mcp__claude-in-chrome__tabs_create_mcp mcp__claude-in-chrome__navigate mcp__claude-in-chrome__read_page mcp__claude-in-chrome__find mcp__claude-in-chrome__computer mcp__claude-in-chrome__javascript_tool mcp__claude-in-chrome__get_page_text
---

# Post PR to Channel

Post a PAYM PR review request by automating the actual Slack workflow form — identical output to clicking the green "▶ PAYM - PR review request" button manually.

## Workflow

### Step 1: Collect inputs

If a PR URL was passed as `$ARGUMENTS`, use it. Otherwise ask the user.

Read `.claude/coworkers-common.md` and present the list of people. Ask the user to pick reviewers by name. Also ask for:
- **Additional info** (optional)
- **Early feedback** (yes/no, default no)

### Step 2: Open Slack and trigger the workflow

1. Use `mcp__claude-in-chrome__tabs_context_mcp` then `mcp__claude-in-chrome__tabs_create_mcp` to open a new tab
2. Navigate to `https://app.slack.com/client/T028G86JN/G01ED169CQY` (#payments_devs in Slack web)
3. Wait for the page to fully load (look for the message composer)
4. Find the **"PAYM - PR review request"** bookmark/shortcut button in the channel header area
5. Click it to open the workflow form modal

### Step 3: Fill the workflow form

The modal has these fields in order:

1. **"Link to the PR?"** — a textarea. Click it and type the PR URL.
2. **"Required Reviewers?"** — a Slack user picker. For each reviewer:
   - Click the "Select users" input
   - Type the reviewer's name (use the `name` from coworkers-common.md)
   - Wait for the dropdown to show matches
   - Click the matching user from the dropdown
   - Repeat for each reviewer
3. **"Additional info"** — a textarea. Click and type the info (skip if empty).
4. **"Early feedback"** — a checkbox labeled "Yes". Click it only if early feedback was requested.
5. Click the **"Submit"** button.

### Step 4: Confirm

Take a screenshot after submitting to verify the message was posted. Report success to the user.

## Important notes

- Use `read_page` and `find` to locate form elements — don't rely on coordinates alone since the Slack UI layout varies
- After clicking the workflow button, wait 2-3 seconds for the modal to render before interacting with form fields
- The user picker dropdown takes ~1 second to populate after typing — wait before clicking a result
- If the workflow button isn't visible, try scrolling the channel header or looking in the bookmarks bar
- If automation fails at any step, take a screenshot, report what happened, and suggest the user fill it manually (the PR URL is already on their clipboard from the script)

## Standalone mode

For terminal-only usage (no Claude), the user can run:
```bash
./cb post-pr <PR_URL>
```
This opens the TUI for reviewer selection, copies the formatted message to clipboard, and opens the Slack channel. The user then clicks the workflow button and fills the form manually.
