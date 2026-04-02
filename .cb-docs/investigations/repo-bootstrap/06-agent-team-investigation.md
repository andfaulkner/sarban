# Investigation: Agent Team Approach for Todo List Execution

**Date:** 2026-04-02
**Status:** VIABLE — recommended for Phase 3 investigations

---

## How Agent Teams Work in Claude Code

### Core Mechanics
- **TeamCreate** creates a team with a shared task list
- **TaskCreate/TaskUpdate/TaskList** manage work items with dependencies and ownership
- **SendMessage** enables direct communication between teammates and the lead
- Each teammate is an independent Claude Code session with its own context window
- The lead (orchestrator) monitors all messages, assigns work, and coordinates

### Key Capabilities
| Feature | Details |
|---------|---------|
| Shared task list | All agents see pending/in-progress/completed tasks with dependencies |
| Direct messaging | Teammates message each other by name; lead sees all |
| Worktree isolation | Each teammate can work in an isolated git worktree (separate branch) |
| Auto-claiming | Teammates self-claim available unblocked tasks |
| Plan approval | Lead can require approval before teammates execute |
| Dependency chains | Tasks can block on other tasks (task B waits for task A) |

### Practical Limitations
| Limitation | Impact |
|-----------|--------|
| No shared state | Teammates don't inherit lead's context — only spawn prompt + CLAUDE.md |
| Token cost scales linearly | 5 teammates = 5x token cost |
| No nested teams | Teammates cannot spawn their own teams |
| One team per lead | Must clean up before starting a new team |
| Coordination overhead | More teammates = more messaging and management |
| No session resumption | If session ends, teammates are lost; must re-spawn |

---

## Viability Assessment for Remaining Todo Items

| Todo Category | Agent Team Fit | Why |
|--------------|---------------|-----|
| **Folder structure investigation** | EXCELLENT | 3 parallel proposals + synthesis agent — canonical use case |
| **Setup script restructuring** | POOR | Sequential work with tight dependencies |
| **Multi-repo git tooling** | MODERATE | Could split by feature (status, commit, PR) |
| **Chrome integration testing** | POOR | Interactive, sequential, needs browser state |
| **Strategic investigations** | EXCELLENT | Independent research tasks, no file conflicts |

### Recommended Team Structure for Phase 3

**Folder Structure Investigation** (the first real job):
```
Team: "folder-structure-investigation"
├── Teammate A: "proposal-architect-1" (Explore/Plan agent)
│   └── Creates Proposal 1 focusing on discoverability + navigation
├── Teammate B: "proposal-architect-2" (Explore/Plan agent)
│   └── Creates Proposal 2 focusing on modularity + scalability
├── Teammate C: "proposal-architect-3" (Explore/Plan agent)
│   └── Creates Proposal 3 focusing on portability + reusability
└── Lead (this session): orchestrates, then synthesizes proposals
```

**Task flow:**
1. Lead creates 4 tasks: 3 proposals (parallel) + 1 synthesis (blocked by all 3)
2. Teammates A/B/C each claim a proposal task and work independently
3. When all 3 complete, lead synthesizes into final recommendation
4. Lead commits the result

---

## Cost-Benefit Analysis

**Without agent team (sequential):**
- 3 proposals done one-at-a-time: ~45 min wall clock, 1x token cost
- Single perspective per proposal (same agent, different prompts)

**With agent team (parallel):**
- 3 proposals done simultaneously: ~15 min wall clock, 3x token cost
- Truly independent perspectives (separate context windows = less cross-contamination)
- Better quality through genuine diversity of approach

**Verdict:** Agent teams are worth the token cost for investigation tasks where diversity of perspective matters. The folder structure investigation is the ideal first test.

---

## Test Plan

Before using agent teams for Phase 3, run a small contained test:
1. Create a 2-person team with a simple task (e.g., "research best practices for polyrepo folder structures")
2. Verify: task creation, assignment, completion, and communication all work
3. Verify: output files are created in the right locations
4. Verify: lead can read and react to teammate results
5. If successful: proceed with full Phase 3 team

---

## Recommendations

1. **Use agent teams for Phase 3** (folder structure investigation) — it's the perfect use case
2. **Use subagents (not teams) for Phase 4** — features are sequential and tightly coupled
3. **Use agent teams for Phase 5** (strategic investigations) — independent research tasks
4. **Don't use agent teams for script restructuring** — too sequential, needs tight coordination
5. **Start with 3 teammates max** — enough for diverse perspectives, manageable coordination
6. **Always use worktree isolation** — prevents file conflicts between teammates

---

## Smoke Test Results

**TeamCreate works** — team and task list were created successfully. However, **spawning teammates with `team_name` fails** due to an iTerm2 CLI compatibility issue (`iTerm2 detected but it2 CLI not installed`). This blocks the full agent team workflow.

**Fallback: Parallel Subagents** — The `Agent` tool without `team_name` works perfectly (used throughout this session for exploration and migration work). Parallel subagent calls achieve the same practical result:
- Multiple agents run simultaneously
- Each has its own context window (independent perspectives)
- Results flow back to the orchestrator for synthesis
- No shared task list, but the orchestrator manages coordination

The main difference: no formal task tracking between teammates, and no direct teammate-to-teammate messaging. For investigation tasks (where agents produce independent outputs), this doesn't matter.

---

## Decision

**USE PARALLEL SUBAGENTS (not formal agent teams) FOR PHASE 3.**

The parallel subagent approach provides the same benefits (independent perspectives, parallel execution) without the iTerm2 compatibility blocker. The orchestrator (this session) manages coordination, synthesis, and commits.

**Approach for Phase 3 (folder structure investigation):**
1. Launch 3 parallel Agent calls, each with a different perspective/focus
2. Each agent writes its proposal to a separate file in `.cb-docs/investigations/repo-bootstrap/`
3. Orchestrator reads all 3, synthesizes into a final recommendation
4. Commit the result

This is functionally identical to the agent team approach for investigation tasks.
