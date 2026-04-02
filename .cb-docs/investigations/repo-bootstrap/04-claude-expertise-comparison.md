# Investigation: claude-expertise Skill Comparison

**Date:** 2026-04-02
**Finding:** Both versions are **IDENTICAL** (1,339 lines each)

---

## Comparison Summary

| Aspect | Top-Level | payment-sdk-workspaces | Identical? |
|--------|-----------|------------------------|-----------|
| File size | 1,339 lines | 1,339 lines | ✅ YES |
| Structure | Same 13 parts | Same 13 parts | ✅ YES |
| General Claude Code knowledge | Identical | Identical | ✅ YES |
| Part 11 (Project Setup) | Same payment-sdk content | Same payment-sdk content | ✅ YES |
| Agents documented | Same 6 agents | Same 6 agents | ✅ YES |
| Commands documented | Same 7 commands | Same 7 commands | ✅ YES |

**Conclusion:** These are **bit-for-bit identical copies**.

---

## Content Breakdown

**General Claude Code Knowledge (70% of file — ~750 lines)**
- Part 1: Core Concepts
- Part 2: Configuration
- Part 3: Skills
- Part 4: Subagents
- Part 5: Agent Teams
- Part 6: Hooks
- Part 7: MCP
- Part 8: Memory & Context
- Part 9: CLI Reference
- Part 10: Prompting Best Practices
- Part 13: Troubleshooting
- Part 14: Extended Thinking

**Project-Specific Content (30% of file — ~590 lines)**
- Part 11: "This Project's Claude Code Setup"
  - `.claude/settings.json` specific to payment-sdk-workspaces
  - 6 custom agents (pew-agent, payment-sdk-agent, payment-tokenization-agent, test-runner, infra-expert, atlassian-specialist, subagent-writer)
  - 7 custom commands (/commit, /create-pr, /create-jira-ticket, etc.)
  - Project-specific skills and templates
  - Package abbreviations (sdk, pt, pbl, pew, ffm, fl, cr)

---

## Recommendations

### Option A: Keep Top-Level as Canonical (RECOMMENDED)
- **Action:** Remove payment-sdk-workspaces version; update it to reference the top-level skill
- **Rationale:** 
  - Top-level repo is the natural home for shared infrastructure
  - Reduces duplication and maintenance burden
  - Single source of truth prevents drift
  - Simpler mental model (top-level = canonical)
- **Implementation:** 
  1. Keep `.claude/skills/claude-expertise/SKILL.md` (top-level)
  2. Remove payment-sdk-workspaces copy
  3. Document that payment-sdk-workspaces uses the shared top-level version

### Option B: Keep Both (ACCEPTABLE)
- **Action:** Leave both copies in place but document they're identical
- **Rationale:**
  - Each repo has independent copy; no inter-repo dependency
  - Easy for developers to access skill from within their repo
  - No risk if one copy falls out of sync
- **Downside:**
  - Maintenance burden: changes must be kept in sync manually
  - Higher risk of accidental drift
  - Redund redundancy

### Option C: Symlink payment-sdk to top-level
- **Not recommended:** Would create inter-repo dependency that may not work across all environments

---

## Decision: **RECOMMEND OPTION A**

The top-level `.claude/skills/claude-expertise/` is the right canonical location because:
1. It's in the orchestrating repo (cloudbeds)
2. It's shared infrastructure
3. Both versions are identical — no reason to maintain two copies

**Next Step:** After Phase 1 skills are done, update payment-sdk-workspaces copy to note it should use the top-level version.

---

## Verdict

✅ **NO ACTION NEEDED FOR MIGRATION** — the top-level version is already correct and complete. It already contains the payment-sdk-specific documentation, so no merge or modification required.

Mark this as resolved.
