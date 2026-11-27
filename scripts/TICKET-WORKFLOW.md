# Ticket Workflow

## The problem

You work on tickets that span 3-4 repos. Switching between tickets means manually remembering which branches to checkout in which repos. If your repos run in Docker, the containers also see whatever branch each repo is on — so you can't have two tickets' code available at once.

## Starting a ticket

```bash
./sb ticket create PROJ-16545
```

No `--repos` needed. The script figures out which repos on its own:

1. Checks if the work-tracker already knows (from prior branch scanning; see `scripts/work-tracker/`)
2. Scans all selected repos for existing branches containing the ticket ID
3. Hits the Jira API, gets the summary, and keyword-matches against repo descriptions
4. Shows what it found and asks you to confirm

It also reads the Jira issue type — Bug (or Defect) becomes `fix/`, Story/Task becomes `feat/`.

After confirmation it creates branches and remembers the mapping.

## Context-switching

```bash
./sb ticket switch PROJ-17000
```

Checks out the right branch in every repo for that ticket. Auto-stashes dirty repos. One command instead of N.

## "Am I on the right branches?"

```bash
./sb ticket status
```

Shows a table: for each repo, what branch it should be on vs what it's actually on. Green check or red X.

## Commands

| What you want | Command |
|---|---|
| Start tracking a new ticket | `./sb ticket create PROJ-1234` |
| Switch all repos to a ticket | `./sb ticket switch PROJ-1234` |
| Check if repos match the ticket | `./sb ticket status` |
| See all tracked tickets | `./sb ticket list` |
| Done with a ticket | `./sb ticket archive PROJ-1234` |

## Worktrees (advanced, rarely needed)

`ticket switch` is fast but each repo can only have one branch checked out. If you need both tickets' code **simultaneously** — comparing behavior, or (with Docker) serving one while you code on the other:

```bash
./sb worktree create PROJ-16545
```

Creates a second copy of each repo's files on the ticket branch inside `repos/<name>/.worktrees/PROJ-16545/`. The original checkout is untouched. If your repos run in Docker Compose, set `SB_WORKTREE_DOCKER_REPO` (see `.env.example`) and `sb worktree` also writes a `docker-compose.override.yml` so Docker sees the worktree copy.

```bash
./sb worktree list       # see active worktree sets
./sb worktree remove PROJ-16545  # clean up
```

You probably won't use `sb worktree` often. `sb ticket switch` covers 90% of context-switching.
