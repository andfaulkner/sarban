---
name: commit
description: Quick commit - commits staged changes (does NOT stage)
argument-hint: "[why]"
allowed-tools: Bash(git commit *) Bash(git diff *) Bash(git log *) Bash(git branch *) Bash(head *)
model: sonnet
---

Commit what is staged with one `git commit`. Do not stage, amend or push. If nothing is staged, say so and stop.

Branch: !`git branch --show-current`
Recent commits:
!`git log -5 --format=%s`
Staged (diff cut at 30,000 chars, file list complete):
!`git diff --staged --stat`
!`git diff --staged -U1 | head -c 30000`
User's note: $ARGUMENTS

Types: feat | fix | docs | style | refactor | test | chore | build | ci | perf | revert

Copy the style of the recent commits above. They are the convention for whichever repo this is: some use `type: description`, others `type(scope): ABC-123 description`. If the branch name carries a ticket ID (`feature/PAYM-123-foo`), include it the way those commits do. Never invent one.

Say what the change does, not which files. Give a why only if the note, conversation or diff states one. Lines under 100 chars. Add a body only if needed.

Use a quoted heredoc so the shell does not run backticks or `$`: `git commit -m "$(cat <<'EOF'`, message, `EOF`, `)"`.

If a hook rejects the commit, show the error and stop. Never use `--no-verify`. Reply with the hash and subject only.
