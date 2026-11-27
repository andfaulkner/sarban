Before proposing a solution, check whether existing tooling or infrastructure already handles the problem — a `./sb` command, a workspace script, an installed skill, a CI workflow, or a platform feature (your CI, translation sync, feature-flag service, or monitoring). If something exists, use or extend it rather than building new.

When building something new is warranted, prefer a deterministic non-AI approach (shell script, git plumbing, API call, cron) unless there's a clear reason the task needs judgment, language understanding, or synthesis. Deterministic tools are testable, repeatable, and cheap to run; reserve Claude-driven steps for the parts that genuinely need reasoning.

When proposing a solution, state which existing tools were checked and why they do or don't fit.
