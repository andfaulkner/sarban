# Bulk rename — other jobs (on request only)

Naming and tagging rules are the same as SKILL.md. `[AIW]` renders blue in
the dash/CLI (`CATEGORY_COLORS` in `scripts/cb-agents-helper.py` and
`scripts/cb-agents-dash.py`).

1. `python3 scripts/cb-agents-helper.py list --json` **once**; candidates =
   `nameSource` ≠ `"user"` or uninformative names, unless the user scopes
   differently. `--archived` only when asked. Never re-list between renames.
2. Fetch prompts for all candidates in **one** Bash call (chain several
   `prompts <id>` commands). `prompts` prints only user-typed prompts, in
   order, harness noise stripped. Keep the default 1000-char truncation — it
   preserves asks and corrections while dropping pasted logs; raise it only
   for a job whose goal stays ambiguous. No subagents — extraction is already
   deterministic and pre-filtered.
3. Skip running jobs (`rename` refuses non-terminal states by design) and
   say so.
4. Apply all renames in as few chained Bash calls as possible (the `[CAT]`
   prefix auto-syncs each sidecar category).
5. Report a table of id, old → new, tag (or —), plus skipped jobs with
   reasons.
