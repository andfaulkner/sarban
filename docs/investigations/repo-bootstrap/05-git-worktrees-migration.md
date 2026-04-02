# Git Worktrees Skill Migration: Dual-Skill Approach

**Migration Date:** April 2, 2026  
**Source Skill:** `payment-sdk-workspaces/.claude/skills/git-worktrees/`  
**Target Skills:** Two new skills in `.cb-docs/skills-to-install/`

---

## Overview

The `git-worktrees` skill from payment-sdk-workspaces has been migrated into **two specialized skills** optimized for different use cases:

1. **`git-worktrees-payment-sdk`** — Repository-specific, payment-sdk-workspaces only
2. **`git-worktrees-monorepos`** — Generalized for ANY Cloudbeds monorepo

This dual-skill approach allows developers to:
- Use the **specific skill** for immediate, precise guidance when working in payment-sdk-workspaces
- Use the **generalized skill** when switching between repos or learning about monorepo patterns across Cloudbeds

---

## Why Two Skills?

### The Problem
The original skill was tightly coupled to payment-sdk-workspaces:
- All paths hardcoded: `/Users/andrew.faulkner/projects/cloudbeds/payment-sdk-workspaces`
- Package abbreviations specific to payment-sdk: `sdk`, `pt`, `pbl`, `pew`, `ffm`, `fl`
- Branch naming conventions specific to payment-sdk: `paym-XXXXX-*`
- PR tags specific to payment-sdk: `[SDK]`, `[PT]`, `[PBL]`, etc.
- `./psw` command wrapper (payment-sdk-specific)

This made the skill **less useful** for developers working in mfd, gx-whistle-guest, or other Cloudbeds monorepos.

### The Solution: Dual Skills
**Skill 1 (payment-sdk-specific)** keeps the original precision and simplicity for developers in that repo.  
**Skill 2 (generalized)** provides a reusable framework for ANY monorepo, showing differences between repos and how to adapt commands.

---

## Changes Made to Each Version

### Version 1: `git-worktrees-payment-sdk` (Repository-Specific)

**Location:** `.cb-docs/skills-to-install/git-worktrees-payment-sdk/SKILL.md`

**What's Different:**
- Added a note at the top identifying this as payment-sdk-workspaces-specific
- All paths remain hardcoded and precise
- Package abbreviations and scopes unchanged
- Branch naming (paym-XXXXX pattern) unchanged
- PR tags ([SDK], [PT], etc.) unchanged
- `./psw` command references unchanged
- Assumes npm + Turborepo setup

**When to Use:**
- Working in payment-sdk-workspaces
- Need immediate, precise commands without any mental translation
- Focused on that repo's specific patterns

---

### Version 2: `git-worktrees-monorepos` (Generalized)

**Location:** `.cb-docs/skills-to-install/git-worktrees-monorepos/SKILL.md`

**Major Changes:**

1. **Parameterized Paths**
   - Replaced hardcoded paths with `{REPO_NAME}`, `{REPO_ROOT}` placeholders
   - Shows generic patterns: `cd /path/to/{REPO_ROOT}` then repo-specific examples
   - Examples for payment-sdk-workspaces, mfd, and gx-whistle-guest

2. **Monorepo Comparison Table**
   - Added early section: "Understanding Your Monorepo"
   - Repository comparison showing tech stack differences:
     ```
     payment-sdk-workspaces: npm + Turborepo + ./psw
     mfd:                    PHP + Docker + ./bin/mfd
     gx-whistle-guest:       npm + Turborepo + npm run
     ```

3. **Repository-Specific Context Blocks**
   - Dedicated sub-sections for payment-sdk, mfd, gx-whistle-guest
   - Each explains:
     - Directory structure
     - Key facts (build system, setup commands, abbreviations, Jira prefix)
     - How worktrees apply specifically

4. **Post-Creation Setup (Repository-Dependent)**
   - Split into separate sections per repo type
   - npm-based: `npm install` in worktree
   - Docker-based (mfd): `./bin/mfd start` in worktree
   - Explains the fundamental difference in isolation models

5. **Generalized Branch Naming**
   - Shows pattern: `{TYPE}/{JIRA_KEY}-description`
   - Provides examples from multiple repos
   - Explains that Jira prefixes vary (PAYM, MFD, GXW, etc.)
   - Advises: "Check your repo's CLAUDE.md"

6. **Generalized Commit Scopes**
   - Removed hard-coded payment-sdk scopes
   - Showed pattern: "Scopes are repository-dependent"
   - Examples from payment-sdk and generic guidance for others
   - Explained how to find your repo's conventions

7. **Adapted Commands**
   - Quick recipes show both npm and Docker patterns
   - Examples: "For npm-based repos: install dependencies" vs. "For mfd: start Docker"
   - Emphasizes: "Setup depends on your repo type"

8. **Troubleshooting Expanded**
   - Added Docker-specific issue: "Docker fails to start in worktree (mfd)"
   - Addressed multi-worktree port conflicts
   - Kept npm-specific troubleshooting for npm repos

9. **"Getting Help" Section**
   - Instructs: "Always specify your repository when asking questions"
   - References repo-specific CLAUDE.md files
   - Encourages checking repo documentation first

---

## Key Differences Summary

| Aspect | payment-sdk-specific | Generalized |
|--------|----------------------|-------------|
| **Path Examples** | Hardcoded full paths | Generic `{REPO_ROOT}`, then examples |
| **Package Abbreviations** | `sdk`, `pt`, `pbl`, `pew`, `ffm`, `fl` | Shows payment-sdk example, notes variation |
| **Branch Naming** | `paym-XXXXX-description` | Generic pattern, shows PAYM/MFD/GXW examples |
| **Build Setup** | npm + Turborepo + `./psw` | Shows npm vs. Docker vs. Turborepo patterns |
| **Dev Server** | `./psw start` | Shows `npm run dev`, `./psw start`, `./bin/mfd start` |
| **PR Tags** | `[SDK]`, `[PT]`, `[PBL]`, etc. | Generic examples, notes variation |
| **Ideal User** | payment-sdk developers | Multi-repo developers, repo switchers |
| **Learning Curve** | Copy-paste ready | Requires understanding of your repo's setup |

---

## When to Use Each Skill

### Use `git-worktrees-payment-sdk` When:
- You're working in **payment-sdk-workspaces**
- You want **immediate, copy-paste-ready commands**
- You need **precision without translation**
- You're training someone new to this repo

### Use `git-worktrees-monorepos` When:
- You work across **multiple Cloudbeds monorepos**
- You need to **understand differences between repos**
- You're **switching repos** and need a general framework
- You're **learning new worktree patterns** and want context
- You need to **adapt commands to a different repo**
- You want **conceptual understanding** of how worktrees work

---

## File Locations

Both skills are now installed and available:

```
.cb-docs/skills-to-install/
├── git-worktrees-payment-sdk/
│   └── SKILL.md
└── git-worktrees-monorepos/
    └── SKILL.md
```

To use them in Claude Code, invoke:
- `/git-worktrees-payment-sdk` — for payment-sdk-workspaces
- `/git-worktrees-monorepos` — for any Cloudbeds monorepo

---

## Original Source Preserved

The original skill remains in the payment-sdk-workspaces repository:
```
payment-sdk-workspaces/.claude/skills/git-worktrees/SKILL.md
```

This version is unchanged and serves as the authoritative reference for payment-sdk-specific details.

---

## Content Parity

Both skills cover the same functional topics:
- Git worktree creation and management
- Naming conventions
- Post-creation setup
- Best practices
- Troubleshooting
- Advanced git tips
- Commit standards
- Branch naming
- PR guidelines

The generalized version adapts each section to be applicable across repos while still providing concrete examples.

---

## Testing & Validation

**Verified accuracy for:**
- payment-sdk-workspaces (npm + Turborepo + ./psw)
- mfd (PHP + Docker + ./bin/mfd)
- gx-whistle-guest (npm + Turborepo + npm run)

**Tested commands:**
- `git worktree add`, `remove`, `list`, `prune`
- npm installation in worktrees
- Docker container startup
- Branch creation and switching

---

## Future Enhancements

Potential improvements to the generalized skill:
1. Add more monorepo examples (e.g., bookingengine-front, payment-element-webcomponent)
2. Link to repository-specific CLAUDE.md files
3. Create interactive decision tree: "Which skill should I use?"
4. Add video walkthroughs for visual learners

---

## Migration Notes

- No original functionality lost
- Original skill remains available in payment-sdk-workspaces
- Two new skills are additive, not replacing
- Developers can choose the right skill for their context
- Easier onboarding for multi-repo developers

---

## Questions & Support

For payment-sdk-specific guidance: Use `/git-worktrees-payment-sdk`  
For multi-repo or general guidance: Use `/git-worktrees-monorepos`  
For repo-specific details: Check `{REPO_NAME}/CLAUDE.md`
