# AI Workspace Analysis

**Date:** 2026-06-16

This analysis examines the `ai-workspace` meta-repository — a wrapper around the Cloudbeds polyrepo ecosystem that provides Claude Code with cross-repo context, tooling, and skills. It identifies pain points around parallel work, worktrees, branch management, and scoping, and proposes concrete improvements.

---

## What It Is

A meta-git-repo that wraps 57+ child git repositories cloned into `repos/`. It provides:

- **`./cb` CLI** — Interactive workspace command center (21 subcommands: setup, multi-repo git, Docker, staging, productivity)
- **Dynamic context generation** — `./cb setup` scans repos, lets you select which to work with (currently 22), and generates:
  - `selected-repos.txt`, `base-branches.txt` — repo selection + branch config
  - `repo-details.md`, `repo-oneliners.txt` — per-repo architecture references
  - `integration-map/` — 6 files mapping how repos interact (federation, npm deps, Docker, APIs)
  - `repo-expert-*` skills — one skill per selected repo (22 skills)
- **45+ skills** — From simple (`/commit`) to autonomous (`/implement-ticket` — full ticket-to-PR pipeline)
- **14+ agents** — Specialized agents (debugger, php-pro, react-specialist, integration-finder, etc.)
- **Plugins** — cb-design (Nebula design system), cb-mfe (MFE translation workflow), slack, superpowers
- **Docker integration** — `mfd-docker-frontend` orchestrates local dev, mounting sibling repos as volumes
- **MCP integrations** — Atlassian, Slack, Chrome, DataDog, LaunchDarkly, Unblocked, Google Calendar

The ecosystem: PHP/Symfony backend monolith (`mfd`) + React micro-frontends via Webpack Module Federation. The MFEs share `mfd-common` as a hub, get orchestrated by `mfd-root`/`mfd-remotes`, and run in Docker containers via Traefik reverse proxy.

---

## Strengths

1. **Cross-repo intelligence is genuinely novel.** The integration map (federation topology, npm dependency graph, Docker service routing, API domain mapping, import heatmap) gives Claude a level of polyrepo understanding that no other AI workspace tool provides. This is the single most valuable thing here.

2. **Dynamic adaptation.** The setup script's "scan, select, generate" pattern means the workspace works for any developer working on any subset of repos. No hardcoded assumptions.

3. **Autonomous ticket pipeline.** The `/implement-ticket` skill is ambitious — it goes from Jira ticket to multiple cross-repo PRs with CI monitoring. The helper scripts (`find-repos.sh`, `setup-branches.sh`, `open-prs.sh`, `monitor-ci.sh`) decompose deterministic steps from judgment calls.

4. **Multi-repo git operations.** `cb-git` covers the common operations well (status, branches, changes, pull, checkout, diff, log, pr) with good formatting and error handling.

5. **Rich CLAUDE.md.** The workspace CLAUDE.md is thorough — base branch per repo, translation workflow, commit conventions, MFD URL format, verification discipline, investigation discipline. This is hard-won knowledge encoded for the AI.

6. **Practical productivity tooling.** `/what-next` aggregates GitHub/Jira/Slack/Calendar signals. `/write-standup-info` generates standups. `cb briefing` auto-runs at 8:15 AM. These solve real daily workflow friction.

7. **Security posture.** Sandbox config with deny-read for credentials, allowed write paths, domain allowlist. Pre-tool-use hook seeds gh token cache. Post-edit hook runs typecheck.

---

## Weaknesses

### Fundamental Architecture Issues

1. **Worktrees are structurally incompatible.** Claude Code's `EnterWorktree` creates a worktree of the *outer* meta-repo. That's useless — the repos under `repos/` are independent git repos. Creating a worktree of `mfd-common` is a separate operation, and the Docker compose still points to the original `repos/mfd-common` via relative paths (`../mfd-common:/app`). There is no way to make Docker see a worktree's files without regenerating the compose config.

2. **Docker compose hardcodes sibling layout.** Every MFE service mounts `../mfd-<name>:/app`. This means:
   - Repos MUST be siblings in `repos/`
   - All Docker containers see whichever branch each repo is currently on
   - You can't have "ticket A's mfd-common" and "ticket B's mfd-common" running simultaneously
   - Worktrees in subdirectories (`.worktrees/`) or elsewhere don't work with Docker

3. **No ticket-to-branch-set mapping.** There's a work tracker (`state.json`) with priority order, but no mapping of "ticket X requires branch Y in repos A, B, C." When you context-switch between tickets, you manually remember which repos to checkout and hope you get them all.

4. **The "where to run Claude" dilemma has no solution.** Running from the workspace gives cross-repo context but drowns the context window. Running from a single repo loses the integration map and workspace skills. The repo-expert skills bridge this somewhat, but they're thin wrappers.

### Operational Pain Points

5. **Context window pressure.** The CLAUDE.md alone is enormous (the horror boundary section is ~200 lines of theatrical repetition that could be 3 lines). Add 22 repo-expert skills, the integration map, repo-details.md, and the system prompt, and you're burning significant context before any work starts.

6. **Setup is slow and fragile.** 24 sequential phases, several calling Claude API (generate repo-details, generate missing CLAUDE.md). Takes minutes. If it fails mid-way, there's no resume — you restart from scratch.

7. **Skill scoping is all-or-nothing.** All 45+ skills are visible in every session regardless of what you're working on. No way to say "for this session, I only care about mfd-payments and payment-sdk-workspaces skills."

8. **Pull across 22 repos is slow and brittle.** One dirty repo or network hiccup blocks the whole operation. No parallelism. No conflict-ahead-of-time detection.

9. **Branch state across repos is invisible.** `cb branches` shows what branch each repo is on, but there's no "expected state" to compare against. You can't tell if mfd-common is on the wrong branch for your current ticket.

10. **Generated context goes stale.** Integration map was generated 2026-04-10 — over 2 months ago. Repo-details.md may reflect old architecture. No staleness detection or auto-regeneration.

---

## Quantitative Findings

### Cross-Repo Ticket Frequency (measured from recent commits)

| Ticket | Repos Touched | Total Commits |
|--------|---------------|---------------|
| PAYM-16545 | 4 (mfd-common, mfd-payments, mfd-heads-and-beds, mfd-core) | 57 |
| PAYM-16602 | 4 (mfd-common, mfd-payments, mfd-core, payment-sdk-workspaces) | 5 |
| PAYM-16694 | 3 (mfd-common, mfd-folio, mfd-core) | 6 |
| PAYM-16579 | 1 (mfd-folio) | 5 |
| PAYM-15999 | 1 (mfd-folio) | 19 |

**3 of 5 recent tickets span 3-4 repos.** Multi-repo tickets are the norm for payments work. The parallel work problem is real and severe.

### Disk Space

| Metric | Value |
|--------|-------|
| Total disk | 926 GB |
| Free disk | 573 GB (62% free) |
| Workspace total | 26 GB |
| node_modules total | ~16 GB (62% of workspace) |
| Largest repos | bookingengine-front (5.4G), gx-whistle-guest (3.3G), mfd (2.6G) |
| Typical MFE repo | 600MB-1GB (dominated by node_modules) |

**Verdict:** Disk is not a constraint. A second full workspace copy (26 GB) would still leave 547 GB free. Even 3-4 concurrent worktree sets of the typical 4-repo ticket would add ~4 GB each.

### Docker Stack

- **Containers run long-term** — current containers have been up 2 weeks. "Start once, keep running" model.
- **10 MFE containers active** (mfd-remotes, mfd-root, mfd-common, mfd-common-externals, mfd-common-libs, mfd-common-permissions, mfd-core, mfd-folio, mfd-heads-and-beds, mfd-payments)
- **Volume mounts use relative paths** (`../mfd-common:/app`) — all point to `repos/` siblings
- **Container restarts happen** individually when a repo's branch changes

**Implication:** Switching tickets means running containers see the new branch immediately via the volume mount. The problem isn't startup time — it's that switching branches in one repo affects ALL running containers that mount it.

### Monorepo Sentiment

Prior work exists on worktree patterns for monorepos (specifically payment-sdk-workspaces in `docs/investigations/repo-bootstrap/` and `docs/skills-to-install/git-worktrees-monorepos/`). No evidence of organization-wide monorepo migration plans. Existing worktree skills focus on single-repo worktrees, not the multi-repo problem.

---

## Alternatives Considered

### 1. Monorepo (Nx/Turborepo)
Combine MFE repos into one monorepo. Worktrees "just work" — one branch = one consistent codebase state.

**Pros:** Solves parallel work, worktrees, branch consistency, and sync issues at the root. Industry-proven.
**Cons:** Massive migration effort across 50+ devs. CI/CD overhaul. Political resistance. Doesn't help with the PHP backend.
**Verdict:** Best long-term solution but impractical short-term.

### 2. Git Submodules
Make repos submodules of the workspace. One workspace branch = one consistent commit per sub-repo.

**Pros:** Worktrees of the workspace include all sub-repos. Branch state is atomic.
**Cons:** Submodules are notoriously painful (detached HEADs, forgotten commits, merge conflicts). Doesn't match independent release cadences.
**Verdict:** Solves the consistency problem but creates worse problems.

### 3. Per-Ticket Workspace Clones
Clone the entire workspace (or the relevant repos) per ticket.

**Pros:** Perfect isolation. True parallel work. No branch confusion.
**Cons:** Disk space (manageable with 573 GB free). npm install per clone is slow. Maintaining parity is manual.
**Verdict:** Viable with disk space management and smart cloning (shallow, reference repos).

### 4. Docker Compose Override Layer
Generate `docker-compose.override.yml` per work context that remaps volume paths to worktrees.

**Pros:** Minimal change to existing setup. Docker sees the right files per ticket.
**Cons:** Can only run one Docker stack at a time (port conflicts). Still need the worktrees to exist.
**Verdict:** Good incremental improvement, not a complete solution.

### 5. Nix/Devenv Per-Ticket
Each ticket gets a fully isolated dev environment with pinned repo states.

**Pros:** Maximum isolation and reproducibility.
**Cons:** Steep learning curve. Heavy tooling overhead.
**Verdict:** Overkill for this problem.

---

## Recommended Approach

Layer improvements from least to most disruptive:

### Layer 1: Ticket-Aware Branch Management

Add a `cb ticket` command that tracks ticket-to-repo-branch mappings:

```bash
cb ticket create PAYM-16745           # prompts for affected repos, creates branches
cb ticket switch PAYM-16745           # checks out all associated branches
cb ticket status                      # shows current ticket context vs actual branch state
cb ticket list                        # shows all tracked tickets
cb ticket archive PAYM-16745          # marks complete, optionally deletes branches
```

Backed by a simple JSON file (`.claude/tickets.json`) mapping ticket IDs to `{repo: branch}` pairs. The `implement-ticket` skill already identifies affected repos — wire it into this system.

### Layer 2: Multi-Repo Worktree Orchestration

Add `cb worktree` that creates coordinated worktrees across repos:

```bash
cb worktree create PAYM-16745         # creates worktrees in all ticket repos
cb worktree enter PAYM-16745          # cd's to workspace-level context for that worktree set
cb worktree list                      # shows all active worktree sets
cb worktree remove PAYM-16745         # cleans up
```

Each worktree set gets a directory like `.worktree-sets/PAYM-16745/` containing symlinks to the individual repo worktrees. Generates a `docker-compose.override.yml` that remaps volumes to the worktree paths.

**Docker integration design:** Since containers run long-term and use volume mounts, switching a ticket context means:
1. Create worktrees in each affected repo (e.g., `repos/mfd-common/.worktrees/PAYM-16745`)
2. Generate a `docker-compose.override.yml` that remaps only the affected volumes:
   ```yaml
   services:
     mfd-common:
       volumes:
         - ../mfd-common/.worktrees/PAYM-16745:/app
   ```
3. `docker compose up -d` picks up the override — only affected containers restart
4. Repos not involved in this ticket keep their existing volume mounts untouched

**Cost per worktree set:** ~4 GB for a typical 4-repo ticket (mostly node_modules). With 573 GB free, this supports 10+ concurrent ticket contexts easily.

**Limitation:** Only one Docker stack at a time (port conflicts). But since the stack runs long-term, this is "which ticket context is Docker pointing at" rather than "start/stop per ticket." Switching takes seconds (compose restart of affected containers) not minutes.

### Layer 3: Context Window Optimization

- **Slim down CLAUDE.md**: Move the horror boundary section to a hook or settings.json denyRead (it's already there). The theatrical repetition wastes ~200 lines of context on something the sandbox already enforces.
- **Lazy skill loading**: Instead of 22 always-visible repo-expert skills, generate a single `/repo-expert` skill that takes a repo name argument and reads the relevant context on demand.
- **Conditional CLAUDE.md sections**: Use `.claude/rules/` files (which are smaller and more targeted) instead of packing everything into one massive CLAUDE.md.
- **Integration map as queryable resource**: Instead of 6 large markdown files, provide a single entry-point skill that loads the relevant section.

### Layer 4: Smarter Sync and Stale Detection

- **Parallel pull**: `cb pull` should pull repos in parallel (background jobs, collect results)
- **Stale context detection**: Track when context files were generated, warn if > N days old, offer to regenerate
- **Conflict-ahead detection**: Before pull, check if local commits would conflict with remote

### Layer 5: Session Scoping

Solve the "where to run Claude" problem with a session concept:

```bash
cb session start PAYM-16745           # sets up scoped context for this ticket
cb session start --repos mfd-payments payment-sdk-workspaces   # manual scoping
```

A session would:
- Set an env var that skills/agents read to scope their behavior
- Generate a temporary `.claude/rules/session-scope.md` that tells Claude which repos matter
- Filter which repo-expert skills are visible
- Pre-load relevant integration map sections

---

## Problems You're Likely to Run Into

1. **Port conflicts with parallel Docker stacks.** Even with volume remapping, you can't run two copies of the frontend stack on the same ports. You'd need port offsetting or only one running at a time.

2. **npm install time.** Each worktree needs its own node_modules. With 10+ MFE repos, that's significant. Mitigate with `npm ci` (faster), shared cache, or reference installs.

3. **Federated type drift.** When worktrees are on different branches, `download-types` pulls types from running remotes — which might be from a different worktree's branch. Type mismatches ensue.

4. **Stale generated context.** The integration map and repo-details are snapshots. As repos evolve, the map drifts. Need either auto-regeneration or staleness warnings.

5. **Skill maintenance burden.** 45+ skills need updating as the ecosystem evolves. No test coverage for most skills. Skills reference specific file paths that may move.

6. **Setup breaks on fresh clone.** If the setup script's Claude API call fails (rate limit, auth), the whole setup stalls. Need graceful degradation.

7. **Memory/context collisions with background jobs.** Multiple Claude sessions (background jobs, foreground session) may modify the same repos or conflict on git state.

---

## Effectiveness Assessment

**Is this approach effective?** Yes, with caveats.

The ai-workspace solves a real problem that no off-the-shelf tool addresses: giving an AI assistant cross-repo context in a polyrepo. The integration map, dynamic repo selection, and autonomous ticket pipeline are genuinely innovative. For **single-ticket, sequential work**, this is excellent.

But it **fails at parallel work** because the underlying constraint — separate git repos sharing a single Docker-compose-defined filesystem layout — can't be abstracted away by the wrapper. The workspace can tell Claude about all the repos, but it can't make git or Docker work differently.

The recommended layered approach (ticket tracking -> multi-repo worktrees -> context optimization -> session scoping) addresses each pain point incrementally without requiring the politically difficult monorepo migration.

---

## Remaining Questions

1. **Is this workspace specific to one developer or team-wide?** (Affects how opinionated improvements can be)
2. **CI/CD structure** — per-repo CI? Cross-repo integration tests?
3. **How many concurrent tickets are truly active?** (work-tracker shows ~25 ticket IDs)
