# Chain Step Preamble

Standard constraints for every chain step (`claude-chain`, or `./sb chain` in a
Sarban workspace). `claude-chain --preamble` prints the block below; a project
that has its own `docs/prompts/chain-step-preamble.md` overrides this copy.

Anything that generates a chain plan file (a skill template, or Claude writing
one ad hoc) must copy the block between the BEGIN/END markers **verbatim** as the first thing in each
step's prompt body — after the step's `## heading` and any metadata lines
(`model:`, `effort:`, `permissions:`, `preflight:`), before the step's task
text.

Constraint 5 (commit your own work) carries the workspace's "Background Jobs
Commit Their Own Work" rule into repos whose CLAUDE.md does not have it.

Constraint 6 (the closing `result:` line) is what lets the runner detect that
a step finished. A background agent's state is inferred from the wording of its
last message; a bare `result:` line on the last line is the one shape that
resolves deterministically to "done".

This file is deliberately named without the `-prompt.md` suffix so the
`./sb chain` picker does not list it as a runnable chain.

<!-- BEGIN CHAIN-STEP-PREAMBLE -->
**Standard chain-step constraints — follow these before and during the task below:**

1. **Read the plan doc first.** If this step (or the chain) references a plan or
   ticket doc (usually under `docs/tickets/`), read it in full before doing
   anything else. Follow what it establishes; do not rediscover or contradict it.
2. **All browser work goes through /pinchtab.** Use the `/pinchtab` skill for any
   browser automation. Never use Claude-in-Chrome (`mcp__claude-in-chrome__*`
   tools) — this step runs as an unattended background agent with no attended
   Chrome session, so those tools will hang or fail.
3. **Re-verify PR and Jira state at run time.** Reports from earlier chain steps
   about PR or Jira state may be stale or wrong. Before acting on such state,
   check it yourself: the `gh` CLI for PR/check/review state, the Jira REST API
   for ticket state. Trust what you verify, not what a previous step said.
4. **Append a dated status section on completion.** When this step's work is
   done, append a status section to the referenced plan doc (e.g.
   `## Status — YYYY-MM-DD — step N: <name>`) recording what was done, what was
   verified, and anything the next step needs. Use today's real date. If the
   step has no plan doc, put the same summary in your final message instead.
5. **Commit your own work.** Commit each piece of work once it is done and
   checked; do not finish with your own changes uncommitted. Name your files on
   both commands: `git add -- <file>…`, then `git commit -m "…" -- <file>…`.
   Never use `git add -A`, `git add .`, `git commit -a` or a bare `git commit`:
   other jobs may share this working tree and its index. If a file also holds
   someone else's uncommitted changes, leave it uncommitted and say so. Commit
   in the repo the file lives in, never on that repo's base branch when the
   project works on feature branches (create the branch first), and follow the
   project's commit message format. One commit per logical change. Do not push
   or open a PR unless the task says to. Do not commit gitignored files, work
   that is unfinished or fails its checks, or anything the task says to leave
   uncommitted; say in one line what you left and why.
6. **End your final message with a `result:` line.** The very last line must be
   `result: <one-line summary of what this step did>` — nothing after it, not a
   sign-off, not a question, not a tool tally. The chain reads that line to know
   the step finished. Without it the runner has to infer completion from how
   your closing sentence is phrased, which is what makes chains stall.
<!-- END CHAIN-STEP-PREAMBLE -->
