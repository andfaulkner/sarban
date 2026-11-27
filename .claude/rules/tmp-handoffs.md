Use `tmp/handoffs/` for ephemeral agent-to-agent handoff documents - research summaries, intermediate findings, context bundles, draft plans that feed a downstream agent. These are working files, not permanent artifacts.

Convention:
- Path: `tmp/handoffs/<descriptive-name>.md` (or `.json`)
- Include a ticket ID prefix when applicable: `tmp/handoffs/proj-1234-research.md`
- The producing agent writes the file; the consuming agent reads it; neither commits it
- Handoffs are local-only and disposable - they survive the session but not a `tmp/` cleanup

Do NOT put handoff docs in `docs/` (permanent, committed) or `.claude/` (workspace config). If the output needs to outlive the task, move it to the appropriate permanent location (`docs/tickets/`, `docs/reference/`, etc.) after the work is done.

Existing `tmp/` conventions still apply:
- `tmp/implement-ticket/` - audit trails from implement-ticket runs
- `tmp/chain-runs/` - chain execution state
- `tmp/coworkers-data.json` - squad setup data (a `setup-coworkers.sh --data` file)
- `tmp/.gh-token-cache` - credential cache
