# Bulk rename — other jobs (on request only)

Naming format, tagging, and lookup rules are the same as SKILL.md:
`[TAG] yy-mm-dd | Description`, tag always present, description conveys what
the subject actually is. The date is each job's **own** `createdAt` (present
in the `list --json` output), formatted `yy-mm-dd` — never today's date for
old jobs. `[AIW]` renders blue in the dash/CLI (`CATEGORY_COLORS` in
`scripts/cb-agents-helper.py` and `scripts/cb-agents-dash.py`).

1. `python3 scripts/cb-agents-helper.py list --json` **once**; candidates =
   `nameSource` ≠ `"user"` or uninformative names, unless the user scopes
   differently. Take each job's date from its `createdAt`. `--archived` only
   when asked. Never re-list between renames.
2. Fetch prompts for all candidates in **one** Bash call (chain several
   `prompts <id>` commands). `prompts` prints only user-typed prompts, in
   order, harness noise stripped. Keep the default 1000-char truncation — it
   preserves asks and corrections while dropping pasted logs; raise it only
   for a job whose goal stays ambiguous. No subagents — extraction is already
   deterministic and pre-filtered.
3. Where a job's thread centres on a Jira ticket or PR whose substance isn't
   clear from its prompts, batch those lookups too — chain the needed
   `gh pr view <n> --repo cloudbeds/<repo> --json title` / Jira REST calls in
   **one** Bash call — so every name describes the actual subject, not just
   an ID.
4. Skip running jobs (`rename` refuses non-terminal states by design) and
   say so.
5. Apply all renames in as few chained Bash calls as possible (the `[CAT]`
   prefix auto-syncs each sidecar category).
6. Report a table of id, old → new, tag, plus skipped jobs with reasons.
