---
name: my-github-prs
description: >
  Scan GitHub and list your currently open pull requests with clickable links,
  grouped by draft/ready status and sorted by most recently updated.
  Use when the user wants to see their open PRs, check their outstanding PR
  workload, or find a specific PR they have in flight.
when_to_use: >
  my open PRs, my github PRs, list my pull requests, open pull requests,
  what PRs do I have open, show my PRs, find my pull requests
---

Run the script and display its output verbatim as markdown. Do not summarize or reformat.

- Default (all your open PRs across GitHub): `./.claude/skills/my-github-prs/my-github-prs.sh`
- Drafts only: `./.claude/skills/my-github-prs/my-github-prs.sh --drafts-only`
- Exclude drafts: `./.claude/skills/my-github-prs/my-github-prs.sh --no-drafts`

If the script fails with a `gh` auth error, tell the user to run `gh auth login`.
