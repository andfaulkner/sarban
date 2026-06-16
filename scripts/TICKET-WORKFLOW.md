# Ticket Workflow

## The problem

You work on tickets that span 3-4 repos. Switching between tickets means manually remembering which branches to checkout in which repos, and Docker always sees whatever branch each repo is on — so you can't have two tickets' code available at once.

## Starting a ticket

```bash
./cb ticket create PAYM-16545
```

No `--repos` needed. The script figures out which repos on its own:

1. Checks if the work-tracker already knows (from prior branch scanning)
2. Scans all selected repos for existing branches containing the ticket ID
3. Hits the Jira API, gets the summary, and keyword-matches against repo descriptions
4. Shows what it found and asks you to confirm

It also reads the Jira issue type — Bug becomes `fix/`, Story/Task becomes `feat/`.

After confirmation it creates branches and remembers the mapping.

## Context-switching

```bash
./cb ticket switch PAYM-17000
```

Checks out the right branch in every repo for that ticket. Auto-stashes dirty repos. One command instead of N.

## "Am I on the right branches?"

```bash
./cb ticket status
```

Shows a table: for each repo, what branch it should be on vs what it's actually on. Green check or red X.

## Commands

| What you want | Command |
|---|---|
| Start tracking a new ticket | `./cb ticket create PAYM-1234` |
| Switch all repos to a ticket | `./cb ticket switch PAYM-1234` |
| Check if repos match the ticket | `./cb ticket status` |
| See all tracked tickets | `./cb ticket list` |
| Done with a ticket | `./cb ticket archive PAYM-1234` |

## Worktrees (advanced, rarely needed)

`ticket switch` is fast but each repo can only have one branch checked out. If you need both tickets' code **simultaneously** — comparing behavior, or Docker serving one while you code on the other:

```bash
./cb worktree create PAYM-16545
```

Creates a second copy of each repo's files on the ticket branch inside `repos/<name>/.worktrees/PAYM-16545/`. The original checkout is untouched. Also writes a `docker-compose.override.yml` so Docker sees the worktree copy.

```bash
./cb worktree list       # see active worktree sets
./cb worktree remove PAYM-16545  # clean up
```

You probably won't use `cb worktree` often. `cb ticket switch` covers 90% of context-switching.
