# PAYM-17589 - ingest everything known about this ticket

Standalone prompt (no chain delimiters). Run with `claude --bg` or paste into a fresh session when
you need an agent that knows the full history of PAYM-17589 before it does anything.

---

You are starting cold on Jira ticket PAYM-17589 (E2E suites for payment-sdk-workspaces, plus the
behaviour fixes they surfaced). Six days of work already happened. Your first job is to load all
of it, verify what is still true, and report the current state. Do not change code, PRs, Jira, or
LaunchDarkly in this session.

Read these files in full, in this order, from the ai-workspace root:

1. `docs/tickets/paym/paym-17589-knowledge-dump.md` - the consolidated dump: inputs and where they
   come from, staging facts, LD state, tier 2 results, validation results, product findings, suite
   follow-ups, tools, gotchas, and what is still owed. Treat it as the index for everything below.
2. `docs/tickets/paym/paym-17589-pr492-validation.md` - the four mechanical checks on PR 492
   (bundle diff, teeth check, fixture drift, flake run) and the split into PR 493.
3. `docs/tickets/paym/paym-17589-psw-e2e-and-unit-test-plan.md` - the original plan and every
   dated status block, including the tier 2 run.
4. `docs/tickets/paym/paym-17589-e2e-review-and-improvements.md` - the review pass and the product
   findings list (section 3.6).
5. `tmp/handoffs/paym-17589-tier2-attempts-log.md` if it exists - 44 numbered attempts from the
   tier 2 run; skip if missing, it is local-only.
6. `scripts/psw-validation/*` - read each script's header comment so you know what tooling exists.

Then verify live state yourself; the docs may be stale (run these with the Bash sandbox disabled):

- `gh pr view 492 --repo cloudbeds/payment-sdk-workspaces --json state,headRefOid,mergeable,statusCheckRollup,reviews`
- `gh pr view 493 --repo cloudbeds/payment-sdk-workspaces --json state,headRefOid,mergeable,statusCheckRollup,reviews`
- `gh api repos/cloudbeds/payment-sdk-workspaces/pulls/492/comments` and the same for 493:
  list any review threads without a reply from `andrew-s-faulkner`.
- Jira: `curl -s -u "$JIRA_EMAIL:$JIRA_API_TOKEN" "https://cloudbeds.atlassian.net/rest/api/3/issue/PAYM-17589?fields=status,comment"`
  with the two variables parsed from the ai-workspace `.env` (never print the token). Confirm the
  status is still "In Progress" and note the newest comment.
- `git -C repos/payment-sdk-workspaces status --short` and `git -C repos/payment-sdk-workspaces log --oneline -5`
  to see where the local checkout is.

Rules while doing this:

- Read-only. No commits, pushes, PR edits, Jira writes, or LaunchDarkly writes.
- `gh`, `curl` to external hosts, and anything touching `~/.config/gh` need the sandbox disabled.
- Plain English, short sentences, no em dashes.

Deliverable: a message of at most 300 words with three parts: (1) current state of PR 492, PR 493
and the ticket, with anything that differs from the docs called out; (2) the open items from the
knowledge dump's "Still owed" section that are still open; (3) the first thing you would do next
and why. Then stop and wait for instructions.
