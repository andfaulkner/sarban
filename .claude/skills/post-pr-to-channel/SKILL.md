---
name: post-pr-to-channel
description: >
  Post a PAYM PR review request to #payments_devs — mirrors the Slack workflow.
  Reads coworkers from .claude/coworkers-common.md, lets you pick reviewers,
  prompts for additional info and early feedback, formats with Slack user ID
  mentions, copies to clipboard, and opens the channel.
when_to_use: >
  post PR to Slack, share PR with team, send PR to payments_devs,
  tag reviewers, post PR for review, share PR link, PR review request
argument-hint: "<PR_URL> [--all] [--info text] [--early-feedback]"
allowed-tools: Bash Read
---

# Post PR to Channel

Post a PAYM PR review request — mirrors the "PAYM - PR review request" Slack workflow.

## Usage

```bash
./cb post-pr <PR_URL> [--all] [--info "text"] [--early-feedback] [--no-open]
```

The script is an interactive TUI. When invoked via this skill, run it in the terminal:

```bash
node scripts/post-pr-to-channel.mjs "$ARGUMENTS"
```

If no URL is provided, the script prompts for it. After reviewer selection it prompts for additional info and early feedback.

## Output Format

The clipboard message matches the Slack workflow bot output:
```
:point_right: *PR link* <URL>
:mag_right: *Reviewers* <@SLACK_ID>, <@SLACK_ID>
:technologist: *Requested by* <@SLACK_ID>
:noted: *Additional info* text
```

When pasted in Slack, this renders identically to the workflow — with clickable user mentions.
