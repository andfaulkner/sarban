# TODO - next steps

- [ ] **2026-09-15: Post `docs/reference/graft-upstream-context-map-proposal.md` to trailhq/Graft today** (`gh issue create -R trailhq/Graft`) — the `contextDirFor` patch is meant to be temporary; upstream needs to see the ask for that to happen
- [x] PAYM-16402: Reset all workspace repos to base branches, create plan doc, create branch
- [x] OSPF: Move chem info into collapsible accordion in Drug Candidates detail panel
- [ ] PAYM-16402: Implement the ticket (pending go-ahead)
- [ ] graft: two-week federation-mode trial, review by 2026-09-29 — run `npx graft stats`; kill criterion: "if `npx graft stats` shows graft used for under about a third of code lookups across a normal fortnight, or graft is seen confidently denying code that lives in excluded trees, run `graft uninstall`, remove the graft patch/guardrails, and keep the bridge-node content as plain docs under `.claude/integration-map/`. Otherwise keep it and stop thinking about it." — see docs/investigations/graft-workspace-integration-plan-2026-09-10.md
- [ ] graft: drop `patches/@nanonets+graft*.patch` and the `GRAFT_CONTEXT_MAP` plumbing once upstream ships a context-map option (see the posted issue above) — see docs/investigations/graft-workspace-integration-plan-2026-09-10.md
- [ ] graft: if the trial shows Claude missing the `graft_*` pointers, add the gated prompt-injection hook fallback (fire only when the prompt contains a code-shaped token) instead of the removed always-on prompt hook — see docs/investigations/graft-workspace-integration-plan-2026-09-10.md
- [ ] graft: watch trailhq/Graft#347 (bare-specifier resolution); when it ships, configure `@cloudbeds/*` aliases and re-check whether the package bridge nodes are still needed — see docs/investigations/graft-workspace-integration-plan-2026-09-10.md
- [ ] graft: run a scoped `--deep` pass (e.g. one small selected repo) once an API key is agreed, measuring cost first — see docs/investigations/graft-workspace-integration-plan-2026-09-10.md
- [ ] graft: consider a `graft blast --format markdown` step in `/create-pr` for the PR body — see docs/investigations/graft-workspace-integration-plan-2026-09-10.md
- [ ] graft: decide whether a ticket worktree under `repos/<parent>-wt-<branch>` should temporarily replace its parent in the index (worktrees aren't selected, so aren't indexed today) — see docs/investigations/graft-workspace-integration-plan-2026-09-10.md
- [x] slack-catchup: Convert markdown links to clickable terminal hyperlinks (OSC 8)
- [x] slack-catchup: Store raw NDJSON data and add --prev flag for replay
- [x] Add todo list location (docs/todos/todo.md) to CLAUDE.md directory structure
- [x] slack-catchup: Format Priority Summary as header on own line with numbered items
- [x] slack-catchup: Archive final output to ./temp/slack-catchups/ (skip for --prev)
- [x] slack-catchup: Limit archive to 10 items, prune oldest after storing new one
