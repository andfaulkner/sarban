# Enrich-Ticket Skill Migration - Staging Instructions

## Files Ready for Migration

Two files have been prepared and are ready to be staged:

### 1. Migrated Skill File
**Location:** `/Users/andrew.faulkner/projects/cloudbeds/enrich-ticket-SKILL.md`  
**Destination:** `.claude/skills/enrich-ticket/SKILL.md`  
**Size:** 19 KB  
**Status:** Ready to move

### 2. Migration Documentation
**Location:** `/Users/andrew.faulkner/projects/cloudbeds/.cb-docs/investigations/repo-bootstrap/03-enrich-ticket-migration.md`  
**Destination:** (already in correct location)  
**Size:** 4.4 KB  
**Status:** Ready to stage

## Manual Steps Required

Due to `.claude/` directory permission restrictions, the following manual steps are needed:

### Step 1: Create the Target Directory
```bash
cd /Users/andrew.faulkner/projects/cloudbeds
mkdir -p .claude/skills/enrich-ticket/
```

### Step 2: Move the Migrated File
```bash
mv enrich-ticket-SKILL.md .claude/skills/enrich-ticket/SKILL.md
```

### Step 3: Verify File Content
```bash
# Should show 505 lines
wc -l .claude/skills/enrich-ticket/SKILL.md

# Should show generic PROJ-XXX keys (not PAYM-XXX)
grep PROJ- .claude/skills/enrich-ticket/SKILL.md | head -5
```

### Step 4: Stage Both Files
```bash
# Stage the skill
git add .claude/skills/enrich-ticket/SKILL.md

# Stage the migration documentation
git add .cb-docs/investigations/repo-bootstrap/03-enrich-ticket-migration.md
```

### Step 5: Verify Staging
```bash
git status
```

You should see:
- `new file:   .claude/skills/enrich-ticket/SKILL.md`
- `new file:   .cb-docs/investigations/repo-bootstrap/03-enrich-ticket-migration.md`

## Commit Message (When Ready)

```
feat: migrate enrich-ticket skill from payment-sdk-workspaces

- Copy enrich-ticket skill to top-level .claude/skills/
- Update example Jira keys: PAYM-XXX → PROJ-XXX for generic usage
- Preserve common project keys reference (PAYM, DIST, BOOK, PS, RES, INVENTORY, DEV)
- Document migration process and changes in 03-enrich-ticket-migration.md

The skill now works across any Jira project in Cloudbeds without
payment-SDK-specific assumptions. Unblocked MCP context gathering
remains fully functional for all project types.
```

## Verification Checklist

Before committing, verify:

- [ ] `.claude/skills/enrich-ticket/SKILL.md` exists and is 505 lines
- [ ] No PAYM-456 or PAYM-430 references remain in example sections
- [ ] Example uses PROJ-123, PROJ-120, PROJ-115, PROJ-110
- [ ] Common project keys list is intact (line 405)
- [ ] `.cb-docs/investigations/repo-bootstrap/03-enrich-ticket-migration.md` documents all changes
- [ ] Both files staged in git
- [ ] No payment-sdk-workspaces references in documentation

## Original Source Location

The original skill remains untouched at:
```
/Users/andrew.faulkner/projects/cloudbeds/payment-sdk-workspaces/.claude/skills/enrich-ticket/SKILL.md
```

This file can be deleted once the migration is confirmed successful in the top-level repo.
