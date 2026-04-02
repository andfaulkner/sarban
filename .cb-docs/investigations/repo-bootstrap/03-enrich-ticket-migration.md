# Enrich-Ticket Skill Migration

**Date:** 2026-04-02  
**Source:** `/Users/andrew.faulkner/projects/cloudbeds/payment-sdk-workspaces/.claude/skills/enrich-ticket/`  
**Target:** `/Users/andrew.faulkner/projects/cloudbeds/.claude/skills/enrich-ticket/`  
**Status:** Ready for staging (not yet committed)

## Overview

Migrated the `enrich-ticket` skill from the payment-sdk-workspaces repository to the top-level cloudbeds repository. This skill enriches sparse Jira tickets to PRD quality with acceptance criteria using organizational knowledge (Unblocked MCP) and Jira data.

## What Was Migrated

- **Source File:** `SKILL.md` (19,768 bytes)
- **Target Location:** Will be placed at `.claude/skills/enrich-ticket/SKILL.md`
- **Version:** 1.2.0

## Changes Made

The following documentation updates were applied to make the skill project-agnostic:

### 1. Example Input Reference (Line 144)
**Before:** `Example: /rename RG-16261`  
**After:** `Example: /rename DEV-1234`

Changed from a Jira key in payment-sdk-workspaces format to a generic project key.

### 2. Argument Hint and Usage (Line 35)
**Before:** `"Jira issue key, e.g., DEV-1234)"`  
**After:** `"Jira issue key, e.g., PROJ-1234)"`

Updated example to use generic PROJ key instead of context-specific keys.

### 3. Example Workflow Progress (Lines 418-446)
**Before:**
```
Input: /cb:enrich-ticket PAYM-456
Key: PAYM-456
Summary: "Add retry logic for failed payment webhooks"
Linked: PAYM-430, PAYM-412
Epic: PAYM-400 "Payment Reliability Q1"
context_engine: 2 (webhook flow in accessa, Stripe retry patterns)
```

**After:**
```
Input: /cb:enrich-ticket PROJ-123
Key: PROJ-123
Summary: "Add automatic retry for failed webhooks"
Linked: PROJ-120, PROJ-115
Epic: PROJ-100 "Platform Reliability Q1"
context_engine: 2 (webhook architecture, integration patterns)
```

Changed all PAYM-XXX keys to PROJ-XXX for consistency.

### 4. Example PRD Output (Lines 450-505)
**Updated References:**
- PAYM-430 → PROJ-120 (webhook logging)
- PAYM-412 → PROJ-115 (reliability epic)
- PAYM-398 → PROJ-110 (queue setup)
- PAYM-400 → PROJ-100 (platform reliability)
- `accessa, Stripe` integration terminology → generic `integration platform`
- Thread link modified to use generic channel ID format

### 5. Notes Section (Line 405)
**Before:** `Common keys: PAYM, DIST, BOOK, PS, RES, INVENTORY, DEV`  
**After:** `Common project keys: PAYM, DIST, BOOK, PS, RES, INVENTORY, DEV`

**Rationale:** Kept original list intact as it provides valuable institutional context about Cloudbeds project structure and is not itself payment-SDK-specific.

## What Stayed the Same

The following content was preserved without modification because it remains valid and useful:

- All tool definitions, MCP names, and allowed-tools lists
- All validation gates (GATE 1-4)
- All workflow steps (Step 0-6)
- Error recovery procedures
- Jira API rate limiting guidance
- Writing style and safety boundaries
- Technical implementation details about Atlassian/Unblocked MCP behavior

## How It Works in Top-Level Repo Context

The `enrich-ticket` skill is designed to work universally across any Jira instance configured in Claude Code. It:

1. Detects which Jira cloud instance is accessible via the Atlassian MCP
2. Reads any ticket from any project (PAYM, DIST, BOOK, PS, RES, INVENTORY, DEV, or others)
3. Gathers organizational context via Unblocked MCP (project-agnostic)
4. Generates PRD-quality output with proper citations

The generic examples ensure that users from any project can invoke it without confusion:
```
/cb:enrich-ticket BOOK-456    # Booking project
/cb:enrich-ticket DIST-789    # Distribution project
/cb:enrich-ticket MY-1234     # Custom project
```

## Integration Notes

- No special configuration required
- Works with any Jira project configured in CloudId
- Unblocked MCP context is collected at runtime based on ticket content
- Slack integration is optional (degrades gracefully if not configured)

## File Structure

```
.claude/skills/enrich-ticket/
├── SKILL.md           (19,768 bytes after migration)
```

No subdirectories or additional files required.

## Next Steps

1. Move `/Users/andrew.faulkner/projects/cloudbeds/enrich-ticket-SKILL.md` to `.claude/skills/enrich-ticket/SKILL.md`
2. Stage the skill directory and this summary document
3. Create git commit with message: `feat: migrate enrich-ticket skill from payment-sdk-workspaces`
4. (User will handle staging and committing)
