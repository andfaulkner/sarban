# TODO - next steps

- [x] 2026-09-15: Post `docs/reference/graft-upstream-context-map-proposal.md` to trailhq/Graft — posted as https://github.com/trailhq/Graft/issues/404
- [x] PAYM-16402: Reset all workspace repos to base branches, create plan doc, create branch
- [x] OSPF: Move chem info into collapsible accordion in Drug Candidates detail panel
- [ ] PAYM-16402: Implement the ticket (pending go-ahead)
- [x] 2026-09-22: graft trial kill criterion fired — removed graft entirely from ai-workspace (patch, guardrails, hooks, MCP entry, settings, dependency); superseded the trial/watch items below — see docs/investigations/graft-workspace-integration-plan-2026-09-10.md
- [x] agents dashboard: Fix pasting multi-line text into "new job" prompt submitting the job instead of inserting the text
- [x] agents dashboard: Strip `[TAG]` prefixes from the prompt sent to Claude when launching a new job via `n` hotkey, but keep the tag in the job name (e.g. `[E2E] Review this PR: link` becomes prompt `Review this PR: link` with job name `[E2E] Review this PR: link`) — done in `Dashboard._edit_and_launch` (scripts/cb-agents-dash.py), covered by `test_edit_and_launch_forwards_key_and_strips_prefix`
- [x] slack-catchup: Convert markdown links to clickable terminal hyperlinks (OSC 8)
- [x] slack-catchup: Store raw NDJSON data and add --prev flag for replay
- [x] Add todo list location (docs/todos/todo.md) to CLAUDE.md directory structure
- [x] slack-catchup: Format Priority Summary as header on own line with numbered items
- [x] slack-catchup: Archive final output to ./temp/slack-catchups/ (skip for --prev)
- [x] slack-catchup: Limit archive to 10 items, prune oldest after storing new one
