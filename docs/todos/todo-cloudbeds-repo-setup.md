----

TODOS FOR REPO
==============

--------------------------------------------------------

INVESTIGATE
===========
For now, place all investigations in the docs/investigations folder

Investigate the following and create a document for each one in the docs/investigations folder:

- [x] Create list of possible investigations for building out the `cb-project-folder-ai` codebase/repo (i.e. the content of the `~/projects/cloudbeds/**` folder)
    - [x] Read the below list of potential experts, features, fixes, and investigations and investigate each one to understand what it would take to create them, how useful they would be, etc.
    - [x] Come up with a list of new investigations to do based on this list and your own thinking
    - [x] Prioritize the investigations
    - [x] Output a document listing the investigations and their prioritization
    - Completed: docs/investigations/repo-bootstrap/00-next-steps-prioritization.md

- [x] Create a list of potential experts to create for this repo container (for both setup and ongoing use)
    - [x] Create a plan for how to create them, and in what order
    - [x] Prioritize them
    - [x] Output a plan document listing them and the plan for creating them
    - Completed: docs/investigations/repo-bootstrap/11-potential-experts.md

- [x] Create a list of other potential features or scripts to create for this repo container (for both setup and ongoing use)
    - [x] Create a plan for how to create them, and in what order
    - [x] Prioritize them
    - [x] Output a plan document listing them and the plan for creating them
    - Completed: docs/investigations/repo-bootstrap/12-potential-features-and-scripts.md

- [x] Investigate what it would look like to get an "agent team" to work on this todo list
    - [x] Create a plan outlining how you'd set this up
    - [x] Decide whether it's the right approach
    - [x] Test it out if it seems like a good idea
    - [x] If it works well, implement it for real and have the agent team work through the todo list
    - Completed: docs/investigations/repo-bootstrap/06-agent-team-investigation.md
    - Result: Formal agent teams blocked by iTerm2 env issue; parallel subagents work equivalently and were used throughout

- [x] Investigate the best file and folder structure for this repo
    - [x] Determine what folders and files you want to have at the top level, and what their purposes are
        - [x] Have 3 separate agents create proposals for this. Put the proposals in a docs/investigations/codebase-folder-structure folder, with each as a separate document. For each proposal:
            - [x] Consider each of the following when creating the proposal, and how any proposed structure would affect each of these:
                - [x] long-term maintainability and scalability of the structure
                - [x] ease of use and navigation for developers working in the repo
                - [x] discoverability of important files and features in the repo
                - [x] the organization and management of the codebase as it grows and evolves over time
                - [x] the integration of new features and experts into the repo in the future
                - [x] the ability to modularize and separate concerns within the polyrepo
                - [x] the ability to collaborate and coordinate work across multiple developers and teams working in the child repos
                - [x] whether it allows this repo to be reused across multiple developers' computers, or if it will lock it down to the specific computer it's set up on (i.e. if it relies heavily on absolute paths, etc.)
            - [x] Clearly outline the chosen structure
            - [x] Clearly outline the reasoning behind the chosen structure
            - [x] Clearly outline the benefits of the chosen structure, and how it addresses the above considerations
            - [x] Clearly outline the potential drawbacks of the chosen structure, and how to mitigate them
        - [x] Have a separate agent come together and review the 3 proposals, compare them, and create a final proposed structure based on the 3 proposals
    - Completed: docs/investigations/repo-bootstrap/08a, 08b, 08c (3 proposals) + 09 (synthesis)
    - Result: repos/, docs/, scratch/, tmp/ structure. Fully implemented and migrated.

    - [x] Determine what files you want to have at the top level, and what their purposes are
    - [x] Come up with an alternate plan for what folders
    - [x] Create a plan for how to structure the folders and files in the repo, and how to use them
    - [x] Create a plan document on how to structure the folders and files

----

BIG BIG BIG
===========
- [x] Test out the new /chrome integration
    - [x] See if it can replace local manual testing
    - [x] See if it can be used for automated testing of a sort
    - [x] See if you can replace Puppeteer MCP as Claude Code's favoured way to work with browser pages
    - [ ] Try to automate creating test PBLs with the chrome integration
        - [ ] Try to automate localized UI testing of PBL with the chrome integration
    - [ ] Try to automate creating test reservations with the chrome integration
    - Completed: docs/investigations/repo-bootstrap/10-chrome-integration-test.md
    - Result: Chrome integration is strictly better than Puppeteer for all current use cases. PBL and reservation automation confirmed viable but not yet implemented as skills.

---

TASKS
=====
## Setup & config scripts
- [x] Create a wizard in setup.sh for populating the .env file
    - Added `setup_env()`: prompts for each field, auto-detects git name/email and GitHub username
- [x] Restructure the setup scripts (find a real home for them)
    - Moved all scripts from .claude/ to scripts/
    - Created top-level `cb` CLI as unified entry point
    - Renamed setup-local-context.sh to setup.sh
- [x] Look for other potential actions to add to statusline.sh
    - Added session cost, lines changed (+N/-M), rate limit warning (>=70%)
- [x] Ensure setup workflow script handles .mcp.json file (if it's not already present)
    - [x] Already handled by `setup-mcp-config.sh` — creates from template, backs up before overwrite
- [x] Statusline symlink setup in startup script
    - [x] Added `setup_statusline()`: offers symlink + settings.json config via jq

## New scripts & features
- [x] Create a nested package git handling script (or utility):
    - [x] Make it possible to display:
        - [x] all git changes in all child repos currently listed in cloudbeds/.claude/selected-repos.txt
            - `./cb status` or `./cb changes`
        - [x] all git changes in the current project (i.e. the cloudbeds folder itself)
            - `./cb status` shows meta-repo changes first
    - [ ] Make it possible to add and commit changes to the staging area from this script (for any of the changes shown, in any child repo)
    - [ ] Make it possible to create PRs from this script (for any of the changes shown, in any child repo)
        - [ ] Allow creating a PR in a child repo from the top level script, without having to cd into the child repo first (or anything along those lines)
        - [ ] Allow coordinating PRs across multiple repos at once
            - i.e. if a change affects multiple repos, make them in parallel
            - This often happens - to implement a specific fix or feature, a change will be required in, say, both mfd-common and mfd-folio, and 2 PRs will thus have to be created for it (one for each affected repo).
                -   It's not limited to 2 repos, it can involve changing any number of repos.
                -   Some features or fixes even involve changes in 6 or more repos (rare but it does happen)
            -   It should be possible for the script to create all of these PRs with a single command
- [x] Make it possible to do other git things you can think of from this script (for any of the repos shown)
    - Added: diff, pull, checkout, log, pr commands to cb-git (via `./cb git <cmd>`)

## Skill migration
- [x] Move the other experts into this folder (out of payment-sdk-workspaces)
    - [x] Migrate enrich-ticket
        - [x] Move payment-sdk-workspaces/skills/enrich-ticket here (to .claude/skills/)
        - [x] Ensure enrich-ticket isn't specific to payment-sdk-workspaces - modify it accordingly to make it work with all cloudbeds software tickets, if needed
            - Updated MCP tool names: mcp__atlassian__* → mcp__claude_ai_Atlassian__* (kept both for fallback)
            - Updated historical_context → research_task (API changed)
            - Added cloud Unblocked + Slack tool variants
    - [x] Migrate claude-expertise
        - [x] Move payment-sdk-workspaces/skills/claude-expertise here (to .claude/skills/)
        - [x] Ensure claude-expertise isn't specific to payment-sdk-workspaces - modify it accordingly to make it work with any use of Claude Code in Cloudbeds (or just in general), if needed
            - Already existed in cloudbeds/.claude/skills/ with identical content. No migration needed.
    - [x] Migrate git-worktrees
        - [x] Move payment-sdk-workspaces/skills/git-worktrees here (to .claude/skills/)
        - [x] Ensure git-worktrees isn't specific to payment-sdk-workspaces - modify it accordingly to make it work in any repo
            - Rewrote to be generic: removed all payment-sdk-specific paths, ./psw commands, package abbreviations
            - Made it work for any repo under repos/
        - [x] Ensure git-worktrees actually includes all needed information
        - [x] Ensure git-worktrees understands and defaults to using Claude Code's approaches for worktree management (i.e. have Claude Code handle it for you in the background once working off a worktree is requested)
            - Added section on Claude Code's built-in `isolation: "worktree"` support

- [x] INVESTIGATE: Do we want to create a top-level CLI tool for working with this repo container, the setup script, etc.?
    - [x] Decide if it's a good approach
        - Yes — created `./cb` as the unified entry point
    - [x] If a CLI tool is a good idea: Make it directly executable
        - `./cb` is executable, supports interactive selector and direct subcommands
    - [x] If a CLI tool is a good idea: Have it act as the centralized point for interacting with this application
        - Routes to: setup, setup-mcp, migrate, git (status/branches/changes/pull/diff/checkout/log/pr)

- [ ] Consider what other generic experts can be moved into this folder from other repos, etc.

- [x] Whitelist other top level files and directories needed in the repo
    - .gitignore updated with deny-all + whitelists for: CLAUDE.md, README.md, cb, scripts/, docs/, tests/, .claude/, package.json, tsconfig.json, vitest.config.ts, etc.

- [x] Create a README.md
    - Created and rewritten twice: once pre-migration, once post-migration centered on the setup script and dynamic repo model

## Testing
- [x] Test the write-standup-update command/skill
    - Completed: docs/investigations/repo-bootstrap/01-standup-skill-test-results.md
    - Result: Skills are well-architected; gh CLI sandbox limitation is environmental, not a bug

---

CONSIDER
========
- [x] INVESTIGATE: do we want to move all pulled repos here into a child "repos" folder?
    - [x] CLAUDE: CREATE A PROS AND CONS LIST FOR THIS IDEA
    - Completed: docs/investigations/repo-bootstrap/08a, 08b, 08c, 09
    - Result: YES — implemented. All repos now in repos/. All paths updated system-wide including ~/.claude/, shell configs, ~/scripts/.
    - Migration script created: scripts/migrate-repos.sh (with Docker-based test suite, 33 tests passing)
- [x] Precede all code folders that are specific to this repo with `.`? That is, instead of ~docs/~, ~.docs/`
    - Decided: NO — docs/ and scripts/ are visible (not dot-prefixed) for discoverability. Only .claude/ stays dot-prefixed (tool config convention).

## IGNORE FOR NOW
- [ ] Examine the Steven P & Nate AI scripts & info repo - see what you can grab

---

LOWEST PRIORITY FOR NOW
=======================
- [ ] Create an agent that understands integration testing (using Puppeteer, etc, maybe?)
    - Note: Chrome integration confirmed as better alternative to Puppeteer (see investigation 10)

---

DONE
====
- [x] Get rid of the .mcp.json file from git repo (but don't erase it)
- [x] Clear unneeded folders and files from top level of repo
