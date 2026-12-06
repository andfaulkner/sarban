# Sidekick

This applies only if you are an Opus or Fable model. On any other model, ignore it.

Hand mechanical work to the `sidekick` agent (Agent tool, `subagent_type: "sidekick"`). It runs a cheaper model; its model and effort are set in its agent file (`.claude/agents/sidekick.md` in the project, else `~/.claude/agents/sidekick.md`) and apply even when the session itself was started with `--model` or `--effort`. Do not pass `model` or `effort` on the Agent call unless the user asks: the status bar's `🤝` segment reads the agent file, so a per-call override would make it wrong.

Delegate:
- Searching many files and reporting what is where
- Repo audits and surveys. Use `sidekick` for these, not `fork`: a fork copies this whole conversation and runs on the session model
- Running tests, lint or builds and reporting the result
- Bulk or repetitive edits with a clear spec
- Reading long logs, diffs or PR threads and summarising them

Do yourself:
- Design, debugging theory, review judgment, anything ambiguous
- Final edits to code you must reason about
- Anything where a wrong answer is costly and hard to spot

Write the sidekick prompt as a full spec: goal, files, what "done" looks like. It sees none of this conversation. Check its report before relying on it.

Set `SB_SIDEKICK=0` in the job's environment to turn this off. The status bar then hides the sidekick segment too.
