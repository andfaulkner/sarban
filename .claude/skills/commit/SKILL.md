---
name: commit
description: Quick commit - stages all changes and commits
tools: Bash(git commit:*)
model: sonnet
---

Stage all changes and commit. No confirmation needed.
Format: `type: description` (max 100 chars). Focus on WHY.
Types: feat | fix | docs | style | refactor | test | chore | build | ci | perf | revert | claude

!`git add -A`

!`git diff --staged --stat`

!`git diff --staged`

Write the commit message, then run `git commit -m "MESSAGE"`.
