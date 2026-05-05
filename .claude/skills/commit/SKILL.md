---
name: commit
description: Quick commit - stages all changes and commits
tools: Bash(git commit:*)
model: haiku
---

Commit staged changes. No confirmation needed. No AI attribution.
Format: `type: description` (max 100 chars). Focus on WHY.
Types: feat | fix | docs | style | refactor | test | chore | build | ci | perf | revert | claude

!`git diff --staged --stat`

!`git diff --staged`

Write the commit message, then run `git commit -m "MESSAGE"`.
