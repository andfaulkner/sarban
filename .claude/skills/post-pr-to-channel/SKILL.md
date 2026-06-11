---
name: post-pr-to-channel
description: >
  Post a PR link to the #payments_devs Slack channel with tagged reviewers.
  Reads coworkers from .claude/coworkers-common.md, lets you pick who to tag,
  composes the message, copies to clipboard, and opens the channel.
when_to_use: >
  post PR to Slack, share PR with team, send PR to payments_devs,
  tag reviewers, post PR for review, share PR link
argument-hint: "<PR_URL> [--all] [--channel <name>]"
allowed-tools: Bash Read
---

# Post PR to Channel

Post a PR link to a Slack channel with tagged reviewers.

## Usage

Run the script:

```bash
scripts/post-pr-to-channel.sh <PR_URL> [--all] [--channel <name>] [--no-open]
```

### Arguments

| Argument              | Description                                         |
|-----------------------|-----------------------------------------------------|
| `<PR_URL>`            | Required. GitHub PR URL                             |
| `--all`               | Tag everyone (except the user) without prompting     |
| `--channel <name>`    | Override channel (default: `payments_devs`)          |
| `--no-open`           | Don't open Slack after copying                       |

## What the Script Does

1. Validates that `.claude/coworkers-common.md` exists and has enrichment data
2. If missing or outdated, runs `scripts/setup/setup-coworkers.sh` to generate it
3. Fetches PR title and repo via `gh pr view`
4. Presents a numbered list of coworkers for selection
5. Composes a Slack message with @mentions
6. Copies to clipboard via `pbcopy`
7. Opens the Slack channel URL in the browser

## When Invoked via Skill

If the user provides a PR URL as the skill argument, run the script directly:

```bash
scripts/post-pr-to-channel.sh "$ARGUMENTS"
```

If no URL is provided, ask the user for the PR URL first.

## Coworkers File

The script reads `.claude/coworkers-common.md` which has the format:

```
# User squad: payment-processing-squad
# Edit freely to add/remove names. Rerun scripts/setup/setup-coworkers.sh --populate to repopulate based on the full given name
# The standup skill uses this list to decide who to name in updates.
# The post to channel skill uses it to select who to tag for tickets

Andrew Faulkner:
  - Slack: andrew.faulkner
  - GitHub: andrew-s-faulkner
  - Email: andrew.faulkner@cloudbeds.com
  - Jira public name: Andrew Faulkner
  - Same squad: true
```

If this file is missing, run `scripts/setup/setup-coworkers.sh` to create it.
If it exists but lacks enrichment data (no `- Slack:` lines), run `scripts/setup/setup-coworkers.sh --populate`.
