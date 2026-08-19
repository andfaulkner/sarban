---
name: commit
description: Quick commit - commits staged changes (does NOT stage)
tools: Bash(git commit:*)
model: sonnet
---

DO NOT run `git add`. Only commit whatever is already staged. If nothing is staged, tell the user and stop.

Format: `type: description` (max 100 chars). Focus on WHY.
Types: feat | fix | docs | style | refactor | test | chore | build | ci | perf | revert

!`git diff --staged --stat`

!`git diff --staged`

Write the commit message, then run `git commit -m "MESSAGE"`.

Do NOT add Co-Authored-By or any Claude attribution.
