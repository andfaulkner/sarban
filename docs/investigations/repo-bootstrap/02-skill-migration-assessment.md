# Investigation: Skill Migration from payment-sdk-workspaces to Top-Level Repo

**Date:** 2026-04-02
**Task:** Assess three skills (enrich-ticket, claude-expertise, git-worktrees) for migration and generalization

---

## Summary

All three skills are candidates for migration, but they require different levels of generalization:

| Skill | Payment-SDK-Specificity | Generalization Effort | Risk | Recommendation |
|-------|------------------------|----------------------|------|-----------------|
| **enrich-ticket** | LOW | SMALL (1-2h) | LOW | Migrate directly |
| **claude-expertise** | MODERATE | SMALL-MEDIUM (1-3h) | LOW-MODERATE | Migrate with modifications; resolve conflict with existing skill |
| **git-worktrees** | HIGH | MEDIUM (2-4h) | MEDIUM | Create separate skills; don't unify |

---

## Detailed Findings

### 1. enrich-ticket

**What it does:** Transforms sparse Jira tickets into PRD-quality descriptions by gathering organizational context and enriching with proper structure (Overview, Requirements, Acceptance Criteria, Technical Context).

**Payment-SDK specificity:** LOW — The core logic is agnostic; only examples reference PAYM project keys.

**Generalization needed:**
- Rewrite example walkthrough to use generic project keys or mark as payment-specific
- Update hardcoded example output references from PAYM to generic format
- All tool calls (Jira MCP, Unblocked MCP, Slack MCP) remain unchanged

**Effort:** SMALL (1-2 hours) — mostly documentation updates
**Risk:** LOW — no architectural changes
**Verdict:** **Green light. Migrate directly.**

---

### 2. claude-expertise

**What it does:** Comprehensive expert knowledge on Claude Code CLI (configuration, skills, agents, hooks, MCP, prompting).

**Payment-SDK specificity:** MODERATE — 90% is general Claude Code knowledge. Parts 11-13 (~400 lines) are entirely payment-sdk-specific, covering:
- Project settings unique to payment-sdk-workspaces
- Six custom agents (pew-agent, payment-sdk-agent, payment-tokenization-agent, test-runner, infra-expert, atlassian-specialist)
- Payment-sdk commands and skills
- Package abbreviations (sdk, pt, pbl, pew, ffm, fl, cr)

**Generalization needed:**
- Remove or replace Parts 11-13 (project setup, agents, commands, templates, abbreviations)
- Add placeholder sections noting where top-level repo would document its own setup
- Keep Parts 1-10 (core Claude Code knowledge) unchanged

**Effort:** SMALL-MEDIUM (1-3 hours) — remove ~400 lines, add placeholders
**Risk:** LOW-MODERATE
**Blocker:** Top-level cloudbeds repo ALREADY has a claude-expertise skill at `/Users/andrew.faulkner/projects/cloudbeds/.claude/skills/claude-expertise/SKILL.md`

**Verdict:** **Conditional green light. Must resolve skill conflict first.**
- Options:
  1. Merge payment-sdk content into existing skill as a new section
  2. Keep payment-sdk as separate specialist skill (e.g., `/payment-sdk-expertise`)
  3. Replace existing skill with unified version covering both general + payment-sdk knowledge
- **Recommendation:** Option 2 — keep them separate and rename payment-sdk version more specifically

---

### 3. git-worktrees

**What it does:** Detailed guide on git worktree workflow, commit standards, and PR guidelines tailored to payment-sdk-workspaces monorepo.

**Payment-SDK specificity:** HIGH — ~70% references payment-sdk-specific paths, package abbreviations, and conventions:
- Hardcoded paths: `/Users/andrew.faulkner/projects/cloudbeds/payment-sdk-workspaces`
- Package abbreviations specific to payment-sdk (sdk, pt, pbl, pew, ffm, fl, cr)
- Branch naming: `paym-XXXXX-description` (PAYM project key)
- PR tags: [SDK], [PT], [PBL], [PEW], [FFM], [FL]
- Post-creation setup assumes npm workspaces + Turborepo
- References payment-sdk-specific helper script (`./psw`)

**Generalization needed:**
- Replace all hardcoded paths with generic placeholders
- Rewrite package abbreviations section
- Change branch naming convention from PAYM-specific to generic
- Update PR tags to generic format
- Restructure to separate "universal worktree patterns" from "payment-sdk-specific conventions"
- Account for monorepo type differences (payment-sdk uses npm + Turborepo; mfd uses PHP + Docker)

**Effort:** MEDIUM (2-4 hours) — extensive find-and-replace + restructuring
**Risk:** MEDIUM
- High volume of changes increases possibility of missing references
- npm workspaces + Turborepo guidance is specific to payment-sdk and may not apply to all Cloudbeds monorepos
- Needs testing in a second monorepo to verify generalization

**Verdict:** **Yellow light. Recommend creating separate skills instead of unifying.**
- **Option A (Recommended):** Create TWO skills
  - `/payment-sdk-expertise` — keeps detailed payment-sdk-specific guidance
  - `/git-worktrees-monorepos` — generic Cloudbeds monorepo approach
  - Lower effort (each is smaller), lower risk, easier to maintain
- **Option B:** Heavily restructure into one skill with conditional sections for different monorepos
  - Higher effort, requires testing in 2-3 repos, more complex maintenance

---

## Action Plan

### Phase 1: Migrate enrich-ticket (ASAP)
1. Copy skill to `.claude/skills/enrich-ticket/`
2. Update example project keys to generic format (or add "payment-focused example" disclaimer)
3. Test in top-level repo
4. Commit

**Effort:** 1-2 hours
**Can run in parallel:** YES

### Phase 2: Resolve claude-expertise conflict
1. Compare existing top-level skill with payment-sdk version
2. Decide on merge strategy (separate skill, merge, or replace)
3. If separating: rename payment-sdk version to something more specific (e.g., `/payment-sdk-expertise`)
4. Implement decision

**Effort:** 1-3 hours
**Depends on:** Decision about skill naming/organization
**Can run in parallel:** YES (if decision is made)

### Phase 3: Decide git-worktrees strategy
1. Decide: Option A (separate skills) or Option B (restructure with conditionals)
2. If Option A: create both skills in `.claude/skills/`
3. If Option B: heavily restructure and test in 2-3 monorepos
4. Commit

**Effort:** 2-4 hours (Option A) or 3-5 hours (Option B)
**Depends on:** Strategic decision
**Can run in parallel:** NO (needs decision first)

---

## Recommendations

1. **enrich-ticket:** Proceed immediately. Green light.

2. **claude-expertise:** 
   - Check for conflicts with existing top-level skill
   - If unifying: merge payment-sdk content as new section
   - If separating: rename payment-sdk version to `/payment-sdk-expertise`
   - Suggested: separating is cleaner and maintains focus

3. **git-worktrees:**
   - Choose Option A (two separate skills) for lower risk and cleaner maintenance
   - Payment-SDK keeps its detailed guidance
   - Generic skill provides patterns for other monorepos
   - Both can co-exist without confusion

---

## Next Steps

- [ ] Migrate enrich-ticket
- [ ] Investigate existing claude-expertise skill and make merge decision
- [ ] Implement claude-expertise strategy
- [ ] Implement git-worktrees strategy (recommend Option A)
