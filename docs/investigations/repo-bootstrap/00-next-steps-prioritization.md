# Next Steps Prioritization for cb-project-folder-ai

**Date:** 2026-04-02
**Source:** Review of `.cb-docs/todos/todo-cloudbeds-repo-setup.md` and current repo state

---

## Current State Summary

The `~/projects/cloudbeds/` repo has solid foundational infrastructure in place:
- 20 selected repos tracked in `.claude/selected-repos.txt`
- 27 skills installed (20 repo-experts + standup writers, commit, create-pr, claude-expertise)
- Setup scripts: `setup-local-context.sh`, `setup-mcp-config.sh`, `statusline.sh`
- `.env` populated with user identity info
- `.mcp.json` configured with puppeteer
- `CLAUDE.md` with comprehensive project documentation

What's missing: folder structure formalization, several skill migrations, multi-repo git tooling, and broader investigation/planning work.

---

## Prioritized Action Plan

### Phase 1: Quick Wins (1 session)

High impact, low effort. Too small to benefit from agent orchestration — just do them.

**1. Test the write-standup-update skill**
- Already built, just needs validation
- Quick checkbox to confirm it works or identify fixes needed

**2. Migrate skills from payment-sdk-workspaces**
- `enrich-ticket` — move to `.claude/skills/`, generalize beyond payment-sdk-workspaces to work with all Cloudbeds software tickets
- `claude-expertise` — move to `.claude/skills/`, generalize to work with any Claude Code usage in Cloudbeds
- `git-worktrees` — move to `.claude/skills/`, generalize to any repo, ensure it includes all needed info and defaults to Claude Code's built-in worktree management
- These are already written; the work is moving + generalizing them

**3. Create a README.md**
- The repo has enough structure now to document its purpose, setup, and usage
- Helps future-you and potential collaborators onboard quickly

---

### Phase 2: Investigate Agent Team Approach

**4. Investigate "agent team" for working through the todo list**
- Explore whether a team of agents can parallelize the remaining work
- Design a plan for how agents would coordinate (task assignment, output locations, review process)
- Test it on a contained task before committing fully
- **Why now:** If this works, it becomes a force multiplier for everything in Phases 3-4. The quick wins from Phase 1 are done, so there's a clearer picture of what's left to orchestrate.

---

### Phase 3: Foundation Work (Enables everything after it)

These are the ideal first real jobs for an agent team if Phase 2 succeeds.

**5. Investigate the best folder structure**
- The todo already calls for 3 parallel proposals + a synthesis agent — perfect for an agent team
- Every other task builds on top of this (skill paths, script locations, repo organization)
- Must resolve the "should repos go in a `repos/` subfolder?" question from the CONSIDER section
- Considerations: maintainability, discoverability, modularity, portability across machines

**6. Restructure setup scripts**
- Depends on folder structure decision (#5)
- Give `setup-local-context.sh`, `setup-mcp-config.sh`, `statusline.sh` a proper home
- Add the `.env` wizard to the setup flow
- Ensure setup workflow handles `.mcp.json` creation and population

---

### Phase 4: High-Value Features

**7. Nested package git handling script**
- Biggest quality-of-life improvement for daily work
- Start with: show all changes across selected repos
- Then add: coordinated commits, cross-repo PR creation
- Key capability: create PRs across multiple repos with a single command (common pattern where a feature touches mfd-common + mfd-folio + others)

**8. Test the Chrome integration (claude-in-chrome)**
- `claude-in-chrome` MCP tools are already available
- Explore whether it can replace Puppeteer MCP for browser interaction
- Test automated PBL creation and localized UI testing
- Test automated reservation creation

---

### Phase 5: Strategic Investigations (Park for later)

**9. List of possible investigations for cb-project-folder-ai**
- Brainstorm and prioritize future investigations
- Better done once foundation is solid

**10. List of potential experts to create**
- Plan and prioritize new experts
- Easier to scope after folder structure and agent team patterns are established

**11. List of potential features/scripts to create**
- Plan and prioritize new features
- Easier to scope after folder structure is settled

---

### Lowest Priority

**12. Integration testing agent (Puppeteer-based)** — Deferred, may be superseded by Chrome integration findings (#8)

**13. Examine Steven P & Nate's AI scripts repo** — Ignored for now per todo list

---

## Key Dependencies

```
Phase 1 (Quick Wins) — no dependencies, do first
    │
    v
Phase 2 (Agent Team Investigation)
    │
    v
Phase 3 (Folder Structure → Script Restructuring)
    │
    v
Phase 4 (Git Tooling, Chrome Integration) — independent of each other
    │
    v
Phase 5 (Strategic Investigations) — informed by all above
```

---

## Decision Log

| Decision | Reasoning |
|----------|-----------|
| Quick wins before agent team | #1-3 are too small to orchestrate; doing them first clears the board |
| Agent team before folder structure | If it works, it accelerates folder structure investigation (3 proposals + synthesis is a natural fit) |
| Folder structure before scripts | Script restructuring depends on knowing where scripts should live |
| Git tooling after foundation | Multi-repo git script needs stable paths and conventions to build on |
| Chrome integration is independent | Can be explored in parallel with git tooling; no structural dependencies |
