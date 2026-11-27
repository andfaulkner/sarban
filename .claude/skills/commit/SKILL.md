---
name: commit
description: Quick commit - commits staged changes (does NOT stage). Text after /commit says what the change is for.
argument-hint: "[what this change is for]"
allowed-tools: Bash(git commit *) Bash(git diff *) Bash(git log *) Bash(git branch *) Bash(head *)
model: sonnet
---

Commit exactly what is staged, with one `git commit`. The user chose what goes into this commit by staging it, so do not stage, unstage, split, amend or push.

## What is staged

Branch: !`git branch --show-current`

Recent commits in this repo:
!`git log -8 --format=%s`

Staged files:
!`git diff --staged --stat`

Staged diff (cut off at 60,000 characters; the file list above is always complete):
!`git diff --staged | head -c 60000`

Note from the user about this commit (often empty): $ARGUMENTS

If the file list is empty, nothing is staged. Say so and stop.

If the diff adds what looks like a live credential (an API key, token, password, private key, or a `.env` file), stop and name the file instead of committing. This is the last point where that is cheap to undo.

## The message

Copy the style of the recent commits above. They are the convention for whichever repo this is: some use `type: description`, others `type(scope): ABC-123 description`. If the branch name carries a ticket ID (`feature/PAYM-123-foo`), include it the way those commits do. Never invent one.

Types: feat | fix | docs | style | refactor | test | chore | build | ci | perf | revert

The subject says what the change does in terms someone scanning `git log` cares about: the behaviour or purpose, not a list of files. Keep every line under 100 characters. No trailing period.

Take the reason for the change from the user's note first, then this conversation, then the diff. If none of them says why the change was made, describe what it does and leave the why out. A guessed motive in the log is worse than none.

Most commits need only the subject. Add a body when a later reader would still need something the subject can't hold: why it was done this way, what it fixes, what it leaves alone on purpose. Write it as plain sentences and do not repeat the file list.

## Committing

Pass the message through a quoted heredoc, so backticks and `$` in it reach git as text instead of being run by the shell:

```bash
git commit -m "$(cat <<'EOF'
subject line

optional body
EOF
)"
```

If git rejects the commit because a hook did not like the message format, fix the message and try again. For any other failure (lint, tests, another pre-commit hook), show the error and stop: fixing files would mean staging them, which this skill does not do. Never pass `--no-verify`.

When the commit succeeds, reply with the short hash and the subject and nothing else.
