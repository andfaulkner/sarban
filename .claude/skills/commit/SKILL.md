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

**Required:** Every commit message must end with a blank line followed by:
```
Co-Authored-By: Claude <noreply@anthropic.com>
```
Use the `-m` flag twice to add the trailer as a separate paragraph:
```bash
git commit -m "type: description" -m "Co-Authored-By: Claude <noreply@anthropic.com>"
```
