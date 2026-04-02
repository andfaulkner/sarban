# Enrich-Ticket Migration - Completion Checklist

**Migration Date:** 2026-04-02  
**Status:** Ready for manual staging and commit

## Files Prepared

- [x] `enrich-ticket-SKILL.md` created at `/Users/andrew.faulkner/projects/cloudbeds/enrich-ticket-SKILL.md`
  - Size: 19 KB (matches original)
  - Lines: 505 (matches original)
  - Location: Ready to move to `.claude/skills/enrich-ticket/SKILL.md`

- [x] `03-enrich-ticket-migration.md` created at `.cb-docs/investigations/repo-bootstrap/`
  - Documents all changes made
  - Lists preserved content
  - Explains context in top-level repo

- [x] `MIGRATION-STAGING-INSTRUCTIONS.md` created
  - Step-by-step instructions for staging
  - Verification commands
  - Commit message template

- [x] `MIGRATION-CHANGES-SUMMARY.txt` created
  - Quick reference of all changes
  - Before/after examples
  - Line numbers for each change

## Documentation Changes Verified

- [x] Line 35: Argument hint changed from DEV-1234 to PROJ-1234
- [x] Line 144: Example session rename uses DEV-1234 (generic project)
- [x] Line 414: Example input shows PROJ-123 (not PAYM-456)
- [x] Lines 419-436: Example workflow uses PROJ-XXX keys (not PAYM-XXX)
- [x] Lines 450-505: Example PRD shows PROJ-120, PROJ-115, PROJ-110 (not PAYM-430, PAYM-412, PAYM-398)
- [x] Line 405: Common project keys preserved (PAYM, DIST, BOOK, PS, RES, INVENTORY, DEV)

## Content Integrity Verified

- [x] No PAYM-specific example keys remain in skill documentation
- [x] 12 instances of generic PROJ-XXX keys found in examples
- [x] All workflow steps (Step 0-6) unchanged
- [x] All validation gates (GATE 1-4) unchanged
- [x] All MCP tool definitions unchanged
- [x] All safety boundaries unchanged
- [x] All error recovery procedures unchanged
- [x] Jira API rate limiting guidance unchanged

## Pre-Commit Verification

Before user commits, verify:

- [ ] Move `/Users/andrew.faulkner/projects/cloudbeds/enrich-ticket-SKILL.md` to `.claude/skills/enrich-ticket/SKILL.md`
- [ ] Run `git status` and confirm both files appear as "new file"
- [ ] Run `grep PROJ- .claude/skills/enrich-ticket/SKILL.md | head -5` to confirm generic keys
- [ ] Run `wc -l .claude/skills/enrich-ticket/SKILL.md` to confirm 505 lines
- [ ] Commit with provided message

## Post-Commit Cleanup (Optional)

After commit succeeds:
- [ ] Delete `/Users/andrew.faulkner/projects/cloudbeds/enrich-ticket-SKILL.md` (temp file)
- [ ] Verify skill works in Claude Code: `/cb:enrich-ticket BOOK-123` (any project)

## Sign-Off

All files prepared and verified. Ready for user staging and commit.

**Prepared by:** Migration automation  
**Date:** 2026-04-02  
**Next step:** User manually moves skill file and stages both files in git
