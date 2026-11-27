# TODO - next steps

- [x] 2026-09-15: Post `docs/reference/graft-upstream-context-map-proposal.md` to trailhq/Graft — posted as https://github.com/trailhq/Graft/issues/404
- [x] PAYM-16402: Reset all workspace repos to base branches, create plan doc, create branch
- [x] OSPF: Move chem info into collapsible accordion in Drug Candidates detail panel
- [ ] PAYM-16402: Implement the ticket (pending go-ahead)
- [x] 2026-09-22: graft trial kill criterion fired — removed graft entirely from ai-workspace (patch, guardrails, hooks, MCP entry, settings, dependency); superseded the trial/watch items below — see docs/investigations/graft-workspace-integration-plan-2026-09-10.md
- [x] agents dashboard: Fix pasting multi-line text into "new job" prompt submitting the job instead of inserting the text
- [x] agents dashboard: Strip `[TAG]` prefixes from the prompt sent to Claude when launching a new job via `n` hotkey, but keep the tag in the job name (e.g. `[E2E] Review this PR: link` becomes prompt `Review this PR: link` with job name `[E2E] Review this PR: link`) — done in `Dashboard._edit_and_launch` (scripts/sb-agents-dash.py), covered by `test_edit_and_launch_forwards_key_and_strips_prefix`
- [x] slack-catchup: Convert markdown links to clickable terminal hyperlinks (OSC 8)
- [x] slack-catchup: Store raw NDJSON data and add --prev flag for replay
- [x] Add todo list location (docs/todos/todo.md) to CLAUDE.md directory structure
- [x] slack-catchup: Format Priority Summary as header on own line with numbered items
- [x] slack-catchup: Archive final output to ./temp/slack-catchups/ (skip for --prev)
- [x] slack-catchup: Limit archive to 10 items, prune oldest after storing new one

## cb agents - Herdr-inspired improvements

Inspired by https://herdr.dev/ comparison (2026-10-22).

### High value, feasible
- [ ] Semantic state detection - parse transcripts for structured signals (tool calls in flight, permission prompts, `result:` lines) instead of pattern-matching prose. Detect "blocked on input" as a first-class state.
- [ ] Lightweight daemon - a small supervisor (`cb agents daemon`) that owns the queue, runs babysit-pr polling, and fires notifications without tying up a Claude session. Survives terminal close.
- [ ] Blocked-job surfacing - when a job is waiting for user input (permission prompt, clarifying question), bubble it to the top with distinct visual treatment
- [ ] Mouse support - clickable rows, tabs, and scroll in the TUI. Not pane splitting, just basic navigation.
- [ ] Token burn rate - show tokens/min per job in the Jobs tab to spot runaway agents before they eat the quota
- [ ] Generic agent launch - `./sb bg --cmd "aider ..."` to track any agent CLI in the dashboard, not just Claude and Devin

### Medium value, more work
- [ ] Multi-machine visibility - SSH into a remote machine's jobs dir to show remote agents alongside local ones (`ssh host 'cb agents-cli list --render-json'` on a timer)
- [ ] Agent-to-agent messaging - a simple channel (file-based or socket) for running jobs to hand context to each other, enabling fan-out beyond sequential chains
- [ ] Process ownership for attach/detach - dashboard or daemon holds the PTY so attach/detach is instant reconnection, not a fresh PTY setup

### Nice to have
- [ ] Lifecycle hooks - on-job-start, on-job-done, on-state-change events that external scripts can subscribe to (composable replacement for `SB_AGENTS_*` env vars)
- [ ] Layout persistence - restore pinned-job positions, tab state, and scroll position after dashboard restart
- [ ] Devin session recovery - auto-detect and reconnect to orphaned Devin sessions after machine restart
