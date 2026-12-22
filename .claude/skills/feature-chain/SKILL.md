---
name: feature-chain
description: >
  Plan a feature and build it, with a chain when the work is big enough for
  one. Sizes the work first: a small or tightly coupled feature is built
  directly in this session. A bigger one gets a plan doc and a chain file, and
  the chain is launched so every step is a normal chain job in ./sb agents,
  watched to the end and reported on. The invoking job stays `working` until
  the last step finishes, and looks into a step that blocks, goes quiet or
  fails, fixing what it safely can. Works in any repository.
  TRIGGER when: the user wants a feature planned AND built by a chain of
  background agents in one go, or says "plan this and run it as a chain".
  NOT for writing a chain file only (create-chain), or a Jira ticket taken to
  PRs in this session (implement-ticket).
when_to_use: >
  plan and build this feature, plan a feature and chain it, feature chain,
  plan then run a chain, build this with a chain, plan doc and chain,
  run it as a chain and watch it, plan and launch background agents
argument-hint: "[TICKET-ID] <feature description> [--review]"
---

# Feature Chain

Work out what the feature needs, then decide whether it is worth a chain
(step 1). If it is not, build it in this session and report. If it is, write
the plan to a doc, turn the plan into a chain file, run the chain, and stay
with it until the last step finishes. Then report what happened.

This skill works in any repository. A chain uses two commands on `PATH`:
`claude-chain` (the runner) and `chain-watch` (detached launch, status, wait).
**Once you have decided to chain, find them** with
`command -v chain-watch claude-chain`. If they are missing:

- In a Sarban workspace (the directory has `./sb` and `scripts/chain-watch.py`),
  use `scripts/chain-watch.py` and `scripts/claude-chain` wherever this skill
  says `chain-watch` and `claude-chain`.
- Anywhere else, when `command -v sarban` finds it, use `sarban chain-watch`
  and `sarban chain` wherever this skill says `chain-watch` and
  `claude-chain` (same options, same project).
- Only when none of these is found, stop and tell the user to install Sarban:
  the release's `install.sh` (it puts `sarban`, `claude-chain` and
  `chain-watch` on `PATH`), or `./sb chain-install` once from a Sarban
  checkout.

**The project** is the git repository you are in (`claude-chain --where`
prints its root). Paths in this skill are relative to that root. Run
`chain-watch` from inside the project every time: it finds the run by the
project and the chain file path.

The run is the same one `claude-chain <file> --stop-on-fail` gives: each step is
its own background job named `[C] <Chain> [n/N] <step>`, folded into one chain
row in `./sb agents`. When this skill runs in a background job, the runner
records that job as the one that launched each step, and the chain row shows
nested under the job's own row.

## Arguments

- A feature description, a ticket ID, or both.
- `--review`: stop after the plan and chain files are written and ask before
  launching. Without it, go straight from planning to launch. When there is no
  chain, stop before the first edit instead: show a short plan and wait for a
  yes.

## 1. Understand the feature and size it

1. If there is a ticket ID, fetch the ticket. If you cannot, ask the user to
   paste it.
2. Read the project's `CLAUDE.md` for its base branch, branch naming, commit
   format and the commands that check the work.
3. Work out which repos change. Usually it is just this one. In a Sarban
   workspace (it has `.claude/selected-repos.txt`): look up unfamiliar terms
   with `/aiw:glossary-search`, read `.claude/repo-details.md` first, then
   `.claude/integration-map/` if it is still unclear. A feature of the
   workspace itself (`scripts/`, skills, docs) changes the workspace repo, not
   one under `repos/`.
4. Read the code you plan to change, and each affected repo's `CLAUDE.md`. Hand
   broad searches to a subagent.
5. Ask the user only when you cannot plan without the answer, and ask
   everything in one message. Otherwise pick the reasonable reading and record
   it under Assumptions in the plan (or in the report, when there is no chain).

### Decide: chain or build it here

A chain costs a plan doc, a chain file and several fresh agents that know
nothing of this session. It pays off only when there is enough separate work.

List the pieces of work that are still to do. A piece is real build work that
can be checked and committed by itself. Tests for a piece belong to that
piece. A final test run, a doc touch-up and a commit are not pieces.

| What the list looks like | Do |
|--------------------------|----|
| Three or more pieces, and each can be handed to a fresh agent through a written plan | Chain |
| One or two pieces | Build it here |
| The pieces keep changing the same few functions, or each depends on details only found while doing the one before | Build it here |
| The user has to make a choice partway through | Build it here |
| You cannot tell | Build it here. You can still chain the rest later |

Running this skill, or asking for "a chain", does not settle it: the user
wants a chain when it makes sense. Chain a smaller job only when the user says
to do so whatever its size ("chain it even though it's small").

Say what you decided and why in one line, for example `Building this directly:
it is one change in two files.` Then carry on without asking. To chain, go to
step 2. Otherwise follow the next section; steps 2 to 8 are only for a chain.

### Build it here

1. With `--review`, show a short plan and wait for a yes.
2. Work on the branch the project's rules call for: a feature branch from the
   base branch, or the current branch in the Sarban workspace repo itself.
3. Build it and run the project's checks (tests, lint). Write a plan doc only
   if the user asked for one.
4. Commit when the project's rules or the user say to, in the project's commit
   format.
5. Report in plain English: what was built, that you did not use a chain and
   why, what you checked and anything that failed, assumptions, branch and
   commits. In a background job, end with `result: <one-line outcome>`.

If the work turns out bigger than it looked and what is left now meets the
chain row of the table, finish and commit the piece you are on, then go to
step 2 for the rest.

## 2. Write the plan doc

Path:

- With a ticket: `docs/tickets/<project>/<project>-<number>-<short-description>.md`
- Without: `docs/todos/todo-<feature-name>.md`

Use the project's own place for plan docs if it has one. Create the directory
if it is missing.

Each chain step is a fresh agent that knows only this doc and its own prompt,
so the plan must stand alone. Include:

- **Goal**: what the feature does and for whom, in two or three sentences.
- **Scope**: what is in, what is out.
- **Assumptions**: every choice you made without asking.
- **Repos and branches**: per repo, the base branch and the feature branch
  name. The base branch is the project's default branch, or the one in
  `.claude/base-branches.txt` for a child repo of a Sarban workspace. The
  Sarban workspace repo itself is worked on its current branch.
- **Commit format**: the project's own, so every step uses the same one.
- **Design**: the files to add or change, what changes in each and why. Name
  real paths, functions and commands.
- **Steps**: numbered, one per chain step. For each: what it delivers, the
  checks that prove it (exact commands), and what it must leave committed.
- **Risks**: what could go wrong and what a step should do if it does.
- **Status**: an empty section at the end. Steps append to it as they finish.

Sizing the steps:

- Use the fewest steps that make sense. A step should end in a state that can
  be checked and committed. If only one or two build steps are left once the
  plan is written, build it here instead (step 1).
- A later step may rely only on what an earlier step left on disk or in git.
- Make the last step a check of the whole feature: run the tests and the lint,
  compare the result with the plan, and write a final status saying what works
  and what does not.
- Add a PR step only if the user asked for PRs.

Commit the plan doc unless git ignores it (in a Sarban workspace
`docs/tickets/` is local-only) or the project would not want it in its
history; then leave it uncommitted and say so in the report.

## 3. Write the chain file

Invoke `/create-chain` and follow it. On top of what it says:

- Each step's task text names the plan doc path and the plan step it carries
  out.
- A step cannot ask anyone a question. Tell each step: "If the plan is unclear,
  choose the most reasonable reading, record the assumption in your status
  section, and carry on."
- Tell each step to check what is already done before it starts, so a rerun of
  the step picks up where the last attempt stopped.
- The preamble already tells each step to commit its own work. Each step's
  text adds the branch to commit on and the commit format, as `/create-chain`
  says, and says not to push unless the plan says to.

Check the file with `claude-chain <file> --dry-run`.

`/create-chain` ends by telling you not to run the chain. That is for chains
the user will launch. This skill launches it.

## 4. Review (only with `--review`)

Show the plan doc path, the chain file path and the step list, and wait for a
yes. Without `--review`, print the same three things in one short message and
continue.

## 5. Launch

```bash
chain-watch start <chain-file>
```

Run it **with the Bash sandbox disabled**. The runner calls `claude --bg`,
which the sandbox blocks, and a runner started inside the sandbox stays in it.

`start` runs `claude-chain <chain-file> --stop-on-fail` in its own session,
started in the project root, so it outlives this Bash call. It prints the
launch log path and writes a run record next to the runner's state file in
the project's `tmp/chain-runs/`. Do not run `claude-chain` (or `./sb chain`)
in the foreground: a foreground command is cut off
after ten minutes.

`start` refuses to launch while a run of the same chain file is still going.

## 6. Watch until the chain ends

Repeat until the chain is finished or you have given up on it:

1. Run this with `run_in_background: true`:

   ```bash
   chain-watch wait <chain-file>
   ```

2. End your turn with one short line, for example
   `Chain running: step 2 of 5 (<chain-file>). Waiting.`
   Do not sleep, poll, summarise or write a `result:` line. A job with a
   background command in flight shows as `working`, and you are called again
   when the command exits.
3. When it exits, read its report and act on the exit code:

   | Exit | Meaning | Do |
   |------|---------|----|
   | 0 | Every step finished | Go to step 8 |
   | 1 | The runner stopped at a step that did not finish | Go to step 7 |
   | 2 | A step is blocked or quiet, or the runner died | Go to step 7 |
   | 3 | Still running, nothing wrong | Run `wait` again |
   | 4 | No run record | `start` never ran; go back to step 5 |
   | other | The watcher itself was killed | Run `status`, then `wait` again |

`wait` returns after 30 minutes at the latest (`--timeout`), so you check in
at least that often. It needs no sandbox override: it only reads files.

If your context was summarised and you have lost the thread, the newest file
in `docs/prompts/` is the chain file, and
`chain-watch status <chain-file>` tells you where things stand.

## 7. When the chain needs attention

**Quiet is not stalled.** A `stale` row in `./sb agents-cli list`, a `pending`
step in the state file, or a job that has written nothing for a while does not
mean the step is stuck. A step running one long command writes nothing until
it ends. Before you touch a job, look for signs of life:

- `claude logs <job-id>` (sandbox disabled) shows what it is doing now.
- The tail of its transcript (the `transcript:` path in the report).
- `git status` and `git log` in the repo it is working in: new edits or
  commits since your last look.

Rerun the chain from step N with:

```bash
chain-watch start <chain-file> -- --start-from N
```

Use this form every time. `--resume` reruns steps that an earlier
`--start-from` skipped. Run it with the sandbox disabled, like every `start`.

### `quiet`: a step has written nothing for 20 minutes

1. Check the signs of life above. If the report says the job has background
   tasks in flight, find out what it is waiting on.
2. If it is alive or waiting on something that will end (tests, a build, CI),
   keep waiting with a longer limit:
   `wait <chain-file> --stall-after <quiet seconds + 1200>`.
3. If two looks ten minutes apart show no change at all and nothing in flight
   that could finish, it is hung. Stop it with `claude stop <job-id>`. The
   runner records the step as stopped and exits. Then treat it as `failed`.

### `blocked`: a step is waiting on input

The report shows what the job needs. Most blocks are not real: the closing
message read like a question, or a rate limit that clears by itself. The runner
fails a step after 15 minutes blocked and retries it once without your help.

- **It clears by itself** (rate limit, API error): run `wait` again with
  `--blocked-after 900`.
- **A question the plan can answer**: you cannot reply to a background job.
  Stop it with `claude stop <job-id>`, wait for the runner to exit (`wait`
  returns 1), write the answer into that step's prompt and the plan doc, and
  rerun from that step.
- **A permission prompt**: the step tried something its permission mode does
  not allow. If the step should not be doing it, fix the prompt and rerun. Do
  not switch a step to `bypassPermissions` without the user's say-so.
- **A question only the user can answer** (a product decision, a destructive
  action, credentials): stop the job, tell the user what is needed and what
  you have done so far, and wait for them.

### `runner-dead`: the runner is gone

The launch log stopped and no exit code was written: the runner was killed, it
crashed, or the machine slept. `wait` only reports this once the step's own job
has stopped, so nothing is running now.

Look at the report's last line. It gives the step to restart from: the next
step if the orphaned job finished its work, the same step if it did not. If it
says nothing is left to run, the chain is finished: go to step 8. Check the
step's deliverable before you trust "finished".

### `failed`: the runner stopped at a step

The report names the step and its job ids. Read the job's closing output
(`output` in its `state.json`, or `claude logs <job-id>`), the plan doc's
status sections, and the git state of the repo it worked in. Then decide:

| What happened | Do |
|---------------|----|
| The work is done and checked, but the job ended badly (no `result:` line, closed on a question, was stopped) | Confirm the deliverable yourself, then rerun from the next step |
| The step's instructions were wrong (bad path, missing context, a check that cannot pass as written) | Fix the step's prompt and the plan doc, rerun from that step |
| The environment failed (`gh` not signed in, VPN down, rate limit, missing tool) | Fix it if you safely can, or wait it out, then rerun from that step. If you cannot, report it |
| The work is wrong (tests fail because the code is wrong) | Add what failed and what to change to the plan doc, then rerun from that step |
| `launch-failed` on the first step, seconds after `start` | `start` ran inside the sandbox. Run it again with the sandbox disabled |

When you edit a step in the chain file, leave its preamble block exactly as it
is.

Make a small fix yourself only when it is a few lines and you can run the
step's checks. Otherwise rerun the step.

Rerun any one step at most twice. If it fails a third time, stop and report
the failure. Do not keep trying.

After every rerun, go back to step 6.

## 8. Report

Gather:

- `chain-watch status <chain-file>`: each step's status and the
  `result:` line it closed with.
- The plan doc's status sections.
- `git log` in each repo the chain touched, for the commits the steps made.
  PR links if any were opened.

Then write the report in plain English, outcome first:

1. Finished, or failed at step N and why.
2. What was built, in two or three sentences.
3. One line per step.
4. Branches, commits and PRs.
5. What the final step checked, and anything that did not pass.
6. Assumptions made, and anything you fixed or reran along the way.
7. Paths: plan doc, chain file, launch log.

Do not say the feature works unless the final step's checks passed. If the
chain failed and you could not recover it, say so plainly and give the command
that reruns it from the failed step.

In a background job, make the very last line
`result: <one-line outcome>`. That line is what turns the job `done`, so it
must not appear before the chain has ended. Commit anything of yours that is
still uncommitted before you write the report.

## Rules

- One run per chain file at a time.
- Never stop a step's job on the strength of `stale` or `quiet` alone.
- Leave other jobs, and the ✅ done marks in the dashboard, alone.
- Do not push or open PRs unless the user asked for them.
- Never use a worktree for a Sarban workspace repo itself.

## Files

| Path | What it is |
|------|------------|
| `chain-watch` | `start`, `status` and `wait` for a chain run (`./sb chain-watch` in a Sarban workspace) |
| `claude-chain` | The chain runner (`./sb chain` in a Sarban workspace) |
| `tmp/chain-runs/<name>-<hash>.run.json` | Run record written by `start` |
| `tmp/chain-runs/<name>-<hash>.state` | The runner's step statuses; removed when every step is done |
| `tmp/chain-runs/logs/<name>-launch-<time>.log` | The runner's output for one launch |
| `~/.claude/jobs/<id>/state.json` | A step job's live state |
