# Changelog

## v0.1.0 — 2026-06-16

### Features
- **sb-ticket**: smart repo discovery — Jira lookup, branch scan, keyword matching
- add /slack-catchup skill and ./sb slack-catchup command
- add sb-worktree for coordinated multi-repo worktree management
- add sb-ticket command for ticket-aware branch management
- **skills**: add PR review skill and clarify SDK package routing
- **post-pr**: automate Slack workflow form submission via Chrome
- **post-pr**: interactive Slack PR review workflow with reviewer selection
- add post-pr-to-channel skill for Slack PR sharing
- **test-ticket**: add baseline capture and diff comparison for reliable bug verification
- **testing**: add argument-hint to test-ticket skill
- **testing**: bring Chrome to foreground during automation
- **testing**: add report generator, test-ticket skill, unit tests (session 3)
- **testing**: add full action script library — MFD navigation, workflows, BE, PBL, navigator
- **testing**: add UI testing foundation — page detection, extension checks, selector registry, action scripts

### Fixes
- **sb-worktree**: clarify help — worktrees are in repos/, not the meta-repo
- **sb-git**: report failed repos during pull for better error visibility
- support flexible coworker name formats and route diagnostics to stderr
- **testing**: recognize property selector page as successful login
- **testing**: wrap login JS calls for fire-and-poll protocol
- **testing**: compact JS snippets for AppleScript limits, fix MFD selectors

### Improvements
- optimize context window — consolidate repo skills, add staleness warnings
- **post-pr-to-channel**: use Slack API instead of Chrome automation
- **setup**: extract coworkers setup with enrichment capabilities
- **test-ticket**: move baseline capture immediately after page load

### Other
- add ticket workflow guide
- **investigations**: analyze ai-workspace parallel work constraints and propose improvements
- add rule preventing worktree isolation on top-level repo
- disable worktree background isolation on top-level repo
- remove update-translations skill in favor of cb-mfe:add-mfe-translations
- implement session auto-export for persistence
- enable auto-export and memory persistence
- remove enrich-ticket skill
- add PAYM-16745 authorization widget specification and timeline
- mark post-pr-to-channel skill as 1/2 complete
- clarify conversation norms to reduce interruptions
- reorganize TODOs - move completed API mapping and coworker tasks to DONE
- document UI testing framework and architecture
- reorganize UI testing prompts into improve-ui-testing directory
- add implementation session prompts for UI testing plan
- add progress checkboxes to session breakdown
- add implementation session breakdown to plan header
- expand action scripts, add prerequisites, fix mapping, add workspace testing
- expand ui testing plan with detailed script organization and workflows
- fix internal inconsistencies in testing plan
- second pass - reframe from test suite to navigation action scripts
- add UI/browser/E2E testing capabilities plan (first pass)

## Pre-release

Initial development of ai-workspace — dynamic repo selection, `./sb` CLI,
setup automation, cross-repo integration mapping, and Claude Code skills/agents
for the Cloudbeds MFD ecosystem.
