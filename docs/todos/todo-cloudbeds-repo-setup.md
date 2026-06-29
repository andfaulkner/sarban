-----------------------------------------------------------------------------
TODOS FOR AI-WORKSPACE REPO
===========================
-----------------------------------------------------------------------------

Current TODOs
=============

- [x] Fix the Claude Code scrollback issues [2026-06-16]
- [x] Set up Claude agents [2026-06-16]
- [x] Get basic polyrepo worktree system working
- [x] Set up fuzzy search in ./cb
- [x] Add docker monitoring/restarting/etc tool to this repo
- [x] Create a tool/skill to keep track of current unread Slack messages
- [x] Fix create-reservation - get it to use APIs

- [x] Deduplicate project permissions allow list (310→301, removed 9 dupes) [2026-06-29]
- [x] Add skill overrides to settings.local.json — 44 rarely-auto-triggered skills set to "name-only", saving ~2.5k tokens/turn [2026-06-29]
- [x] Confirm bgIsolation: "none" already set in project settings (lets bg jobs edit in-place) [2026-06-29]

- [ ] Build proper custom sandboxes (multipass VM is the way to go)

- [x] Try to automate creating test reservations with the chrome integration
    - [x] Try to create a script to automatically generate test reservations on an existing property
    - [ ] Create a script that lets you select from the properties in the Google spreadsheet to open in the browser: https://docs.google.com/spreadsheets/d/1NUOLw008mdzYAHb0-ZuMHeVi0LxvAm7v_BZIz8x1tno/edit?usp=sharing
    - [x] Chrome integration: automate test workflows
    - [x] Try to automate creating test PBLs with the chrome integration
    - [ ] Try to automate localized UI testing of PBL with the chrome integration
    - [x] Test reservation creation script
    - [x] Add a create-test-reservation.sh script
        - Link ./cb tool to it
        - Allow user to select from the scraped list of properties

### UI/Browser/E2E Testing Capabilities (2026-06-10)
- [ ] Phase 1: Foundation — Detection & Verification Infrastructure
    - [ ] 1A: Page load detection library (scripts/testing/page-detection.js)
        - Detect LOADING / LOADED / ERROR / AUTH_REQUIRED / BLANK states per app (MFD, BE, PBL)
        - Usable by both Playwright and Claude-in-Chrome
    - [ ] 1B: Chrome extension state verification
        - MFD Frontend Utility: check front_url cookie → confirm extension is active
        - BE Dev Tools: check localhost:3000 responding + script sources redirected
    - [ ] 1C: Staging health check (scripts/testing/staging-health.js)
        - Pre-test HTTP checks against staging URLs
    - [ ] 1D: Centralized selector registry (.claude/testing/selectors/)
        - YAML files mapping MFD pages → routes, loaded indicators, key element selectors
- [ ] Phase 2: Navigation & Page Management
    - [ ] 2A: Playwright-based page navigator (scripts/testing/navigate.ts)
        - Headless mode (Playwright-launched) and CDP-attached mode (user's Chrome)
        - Hash-router aware navigation, wait-for-loaded, screenshot capture
    - [ ] 2B: Jira ticket → test page mapping (.claude/testing/ticket-page-map.yaml)
        - Map Jira components, labels, repo names → MFD routes / app targets
    - [ ] 2C: Visual inspection prompt workflow
        - Navigate → detect loaded → screenshot → prompt user → await confirmation
- [ ] Phase 3: Test Data Management
    - [ ] 3A: Enhanced test property catalog with recommended use cases
    - [ ] 3B: Test reservation lifecycle (create in specific states, cleanup)
    - [ ] 3C: PBL test flow (create → extract URL → open → verify → optionally pay)
- [ ] Phase 4: Automated Testing Framework
    - [ ] 4A: MFD Playwright test framework (tests/e2e/)
        - Auth setup (storageState), smoke tests per page, flow tests for critical paths
        - Page Object Models for major MFD pages
    - [ ] 4B: Booking Engine test integration (leverage existing booking-engine-e2e-tests)
    - [ ] 4C: PBL Playwright tests
- [ ] Phase 5: Orchestration — test-ticket skill
    - [ ] 5A: Create test-ticket skill (.claude/skills/test-ticket/SKILL.md)
        - Parse Jira ticket → classify app/pages → select environment → check prerequisites → run automated tests → open for inspection → interactive steps → report
    - [ ] 5B: Ticket-page mapping table
- [ ] Phase 5.5: Test Reporting
    - [ ] Create HTML report template (scripts/testing/report-template.html)
    - [ ] Create report generator script (scripts/testing/generate-report.js)
        - Accepts JSON test results + screenshot paths
        - Renders pass/fail, timestamps, screenshots, staging URL links
        - Auto-opens in browser
    - [ ] Set up .test-reports/ directory (gitignored, subfolder per run)
- [ ] Phase 6: Additional Testing Capabilities
    - [ ] 6A: Feature flag awareness (set flags via browser extension overrides only, never LD directly)
    - [ ] 6B: Console error monitoring during test flows
    - [ ] 6C: Network request validation (intercept API calls, report 4xx/5xx)
- [ ] Phase 7: Maintenance & Evolution
    - [ ] 7A: Selector validation script (periodic check that selectors still resolve)
    - [ ] 7B: Test suite growth (promote ephemeral ticket tests to permanent suite)
    - [ ] 7C: Selector auto-discovery (when selectors break, propose updated ones)
- [ ] Phase 8 (placeholder): Whistle / Guest Experience testing
    - Existing Playwright tests in gx-whistle-guest; integrate when needed
- [ ] Phase 9 (planned, not built): implement-ticket integration
    - Add optional --verify flag to implement-ticket that invokes test-ticket after CI passes

- [ ] /implement-ticket skill improvements
    - [ ] Consider removing the --auto plan review checkpoint once the skill has proven reliable across 5-10 real tickets
    - [ ] Graduate /implement-ticket implementation phase to parallel sub-agents for independent repos (dependency ordering already identifies which repos are independent — parallelize across independent chains, keep sequential within a chain)
    - [ ] Build headless mode wrapper (scripts/auto-ship.sh) using Claude Agent SDK
        - Shell script creates a git worktree, launches `claude -p` with --dangerously-skip-permissions
        - Posts Slack summary on completion (PR links, CI status, failures)
        - Cleans up worktree if all PRs green
        - Requires sandboxed environment (Multipass VM or Docker) — never run unsandboxed
        - Prerequisite: /implement-ticket must work reliably in interactive mode first (5-10 successful runs)
        - Optional: launchd/cron trigger that polls Jira for "Ready for Dev" tickets

### Coworkers & PR Sharing
- [x] Rename squad-members.md to coworkers-common.md
- [x] Create setup-coworkers.sh script (replaces setup-squad.sh)
    - Parses old format (- Name) and new enriched format (- Name: with fields)
    - Supports --overwrite, --populate, --data <json> modes
    - Enriches with Slack username, GitHub username, Email, Jira public name, squad membership
    - Uses gh API for GitHub lookups, accepts pre-fetched JSON data
    - Handles bare names (no colon/dash) added by users
    - All status messages go to stderr to avoid corrupting JSON in pipelines
- [x] Update all references from squad-members.md to coworkers-common.md (.gitignore, skills, scripts)
- [x] Populate coworkers-common.md with data from Slack MCP, git history, and Jira
- [x] Create post-pr-to-channel script with interactive TUI
    - Node.js TUI with arrow keys, Space for multi-select, Tab for favourites
    - Favourites float to top (stored in tmp/.favourite-reviewers)
    - Fetches PR title via gh, copies Slack message to clipboard, opens channel
    - Registered as `./cb post-pr` command
- [x] 1/2 Create /post-pr-to-channel Claude Code skill wrapper
    - [x] Get /post-pr-to-channel Claude Code skill wrapper to actually work

### Workspace improvements (from docs/investigations/workspace-improvement-analysis.md)
- [ ] Create shared shell library (`scripts/lib/common.sh`) — deduplicate colors (21 scripts), logging helpers (~10), selected-repos loading (8) [2.1] (effort: medium)
- [ ] Unify CLI command definitions — generate `show_help()` from the `COMMANDS` array instead of maintaining three independent lists [2.3] (effort: medium)
- [ ] Add `./cb clean` command with retention policies — session exports >30d, test reports keep last 5, tmp >7d [2.4] (effort: medium)
- [ ] Expand test coverage to critical scripts — `cb-git` (365 lines), `cb-ticket` (686), `cb-worktree` (340) first, then `standup.sh`, `launch-frontend.sh` [2.5] (effort: high)
- [ ] Extract CLAUDE.md sections into conditional `.claude/rules/` files — Translation Workflow (~40 lines), Investigation Discipline (~15), MFD URL Format (~10), etc. [2.6] (effort: low)
- [ ] Create `./cb health` command — stale context files, missing repos, broken symlinks, docs convention violations, disk usage, git credential health [3.1] (effort: high)
- [ ] Add basic CI with GitHub Actions — `npm test`, ShellCheck on all `.sh` files, docs convention validation [3.2] (effort: medium)
- [ ] Modularize the `cb` CLI — each command as a file in `scripts/commands/`, thin dispatcher with auto-discovery, metadata alongside command [4.1] (effort: high)
- [ ] Generate script dependency map — `cb` → `cb-git`, `cb-ticket` → `cb-git`, etc. → `docs/reference/script-dependencies.md` [4.2] (effort: low)

- [ ] Fix "-expert" skills so they're more useful [or alternatively remove them]
  - More emphasis on giving some direct info IN the skill
    - But also tell it where to get more info if the skill is invoked
    - Treat each skill as creating an actual semi-specialization in the repository
    - But don't make them too big

- [x] After creating skills for each repo, have Claude Code create a new repo-integrations.md doc. This is done by reading all of the codebases and figuring out how they interact. Use the integration-finder agent.

- [x] Move all setup scripts into a scripts/setup folder. Change all scripts etc. that reference it accordingly.

- [ ] Get rid of the Slack webhook concept

### Skill migration
- [ ] Add commit/PR capabilities to cb-git:
    - [ ] Make it possible to add and commit changes to the staging area from this script (for any of the changes shown, in any child repo)
    - [ ] Make it possible to create PRs from this script (for any of the changes shown, in any child repo)
        - [ ] Allow creating a PR in a child repo from the top level script, without having to cd into the child repo first (or anything along those lines)
        - [ ] Allow coordinating PRs across multiple repos at once
            - i.e. if a change affects multiple repos, make them in parallel
            - This often happens - to implement a specific fix or feature, a change will be required in, say, both mfd-common and mfd-folio, and 2 PRs will thus have to be created for it (one for each affected repo).
                -   It's not limited to 2 repos, it can involve changing any number of repos.
                -   Some features or fixes even involve changes in 6 or more repos (rare but it does happen)
            -   It should be possible for the script to create all of these PRs with a single command
- [ ] Consider what other generic experts can be moved into this folder from other repos, etc.
- [ ] Examine the Steven P & Nate AI scripts & info repo - see what you can grab

### Lowest priority
- [ ] [LOW PRIORITY] Create an agent that understands integration testing (using Puppeteer, etc, maybe?)
    - Note: Chrome integration confirmed as better alternative to Puppeteer (see investigation 10)
- [ ] [LOW PRIORITY] Set the "Symlink to repos" script action up so it allows grabbing from multiple locations
    - Those locations should all be scanned for the next step of the setup script (that is)

-----------------------------------------------------------------------------
-----------------------------------------------------------------------------

DONE
====

2026-05-30
----------
### API Route Map
- [x] Map all API routes across every repo in ./repos to their source files
- [x] Map frontend files that call REST API routes
- [x] Map backend-to-backend REST calls
- [x] Map gRPC route calls (reference docs/reference/payments-processing-service-grpc-route-map.md)
- [x] Write comprehensive output to docs/reference/api-route-map.md
- [x] Document PlantUML usage in CLAUDE.md
- [x] Add reference to docs/reference/ in CLAUDE.md so Claude knows to consult these docs
- [x] Create regeneration script at scripts/recreate-api-routes/regenerate-api-route-map.sh
    - Script calls clone-all-repos-for-api.sh to pull needed repos
    - Script warns user it takes ~30 min and confirms before running
    - Script displays last-updated date and advises against re-running if recent
    - Script writes last-run date to scripts/recreate-api-routes/last-run.txt
    - Script writes output to docs/reference/api-route-map.md
- [x] Wire regeneration script into ./cb as a menu option
- [x] Add category-based sorting to ./cb interactive menu
    - Tab hotkey toggles between 3 sort modes: category (default), original, alphabetical
    - Category mode groups items: Workspace, Git, Frontend, Productivity, Staging, Docs, Testing
- [x] Create and push CLAUDE.md files for all repos missing them:
    - [x] [MERGED] mfd-common-externals
    - [x] [MERGED] mfd-common-libs
    - [x] [MERGED] mfd-docker-frontend
    - [x] [MERGED] mfd-integrations
    - [x] [MERGED] mfd-modules
    - [x] [MERGED] mfd-payments
    - [x] [MERGED] mfd-remotes
    - [x] [MERGED] mfd-translations
    - [x] [PR]     webpack-module-federation-types-plugin

- [x] Create a tool to keep track of Jira tickets

- [x] Create a tool to automatically log in and open a selected hotel in the browser

2026-04-03
----------
- [x] Get rid of the .mcp.json file from git repo (but don't erase it)
- [x] Clear unneeded folders and files from top level of repo
- [x] Create list of possible investigations for building out the `cb-project-folder-ai` codebase/repo
    - Read the below list of potential experts, features, fixes, and investigations and investigate each one
    - Come up with a list of new investigations, prioritize them
    - Completed: docs/investigations/repo-bootstrap/00-next-steps-prioritization.md
- [x] Create a list of potential experts to create for this repo container (for both setup and ongoing use)
    - Created plan, prioritized them
    - Completed: docs/investigations/repo-bootstrap/11-potential-experts.md
- [x] Create a list of other potential features or scripts to create for this repo container (for both setup and ongoing use)
    - Created plan, prioritized them
    - Completed: docs/investigations/repo-bootstrap/12-potential-features-and-scripts.md
- [x] Investigate what it would look like to get an "agent team" to work on this todo list
    - Created plan, tested it
    - Completed: docs/investigations/repo-bootstrap/06-agent-team-investigation.md
    - Result: Formal agent teams blocked by iTerm2 env issue; parallel subagents work equivalently and were used throughout
- [x] Investigate the best file and folder structure for this repo
    - 3 separate agents created proposals (discoverability, modularity, portability)
    - Synthesis agent reviewed and created final proposal
    - Completed: docs/investigations/repo-bootstrap/08a, 08b, 08c (3 proposals) + 09 (synthesis)
    - Result: repos/, docs/, scratch/, tmp/ structure. Fully implemented and migrated.
- [x] Test out the new /chrome integration
    - Can replace local manual testing, can replace Puppeteer MCP
    - Completed: docs/investigations/repo-bootstrap/10-chrome-integration-test.md
    - Result: Chrome integration is strictly better than Puppeteer for all current use cases
- [x] Create a wizard in setup.sh for populating the .env file
    - Added `setup_env()`: prompts for each field, auto-detects git name/email and GitHub username
- [x] Restructure the setup scripts (find a real home for them)
    - Moved all scripts from .claude/ to scripts/
    - Created top-level `cb` CLI as unified entry point
    - Renamed setup-local-context.sh to setup.sh
- [x] Look for other potential actions to add to statusline.sh
    - Added session cost, lines changed (+N/-M), rate limit warning (>=70%)
- [x] Ensure setup workflow script handles .mcp.json file (if it's not already present)
    - Already handled by `setup-mcp-config.sh` — creates from template, backs up before overwrite
- [x] Statusline symlink setup in startup script
    - Added `setup_statusline()`: offers symlink + settings.json config via jq
- [x] Create a nested package git handling script (cb-git)
    - Display: status, branches, changes across all selected repos + meta-repo
    - Operations: diff, pull, checkout, log, pr
    - Accessible via `./cb git <cmd>` or `./cb status`, `./cb changes`, etc.
- [x] Move the other experts into this folder (out of payment-sdk-workspaces)
    - enrich-ticket: migrated, generalized for all Cloudbeds Jira projects
    - claude-expertise: already existed at top level with identical content
    - git-worktrees: rewrote as generic monorepo skill, added Claude Code worktree support
- [x] INVESTIGATE: Do we want to create a top-level CLI tool?
    - Yes — created `./cb` as unified entry point with interactive selector and direct subcommands
    - Routes to: setup, setup-mcp, migrate, git (status/branches/changes/pull/diff/checkout/log/pr)
- [x] Whitelist other top level files and directories needed in the repo
    - .gitignore updated with deny-all + whitelists for: CLAUDE.md, README.md, cb, scripts/, docs/, tests/, .claude/, package.json, tsconfig.json, vitest.config.ts
- [x] Create a README.md
    - Created and rewritten: centered on setup script and dynamic repo model
- [x] Test the write-standup-update command/skill
    - Completed: docs/investigations/repo-bootstrap/01-standup-skill-test-results.md
    - Result: Skills are well-architected; gh CLI sandbox limitation is environmental, not a bug
- [x] INVESTIGATE: do we want to move all pulled repos here into a child "repos" folder?
    - Completed: 3 proposals + synthesis. YES — implemented.
    - All repos now in repos/. All paths updated system-wide including ~/.claude/, shell configs, ~/scripts/
    - Migration script created: scripts/migrate-repos.sh (with Docker-based test suite, 33 tests passing)
- [x] Precede all code folders that are specific to this repo with `.`?
    - Decided: NO — docs/ and scripts/ are visible for discoverability. Only .claude/ stays dot-prefixed.

---

2026-04-08
----------
- [x] Fix clone script
- [x] Change "this may take a minute" to "This may take a few minutes" in the setup script
- [x] Change "Backed up existing config to cloudbeds/tmp/mcp/settings/.mcp.json-$DATE" to "Moved existing config to cloudbeds/tmp/mcp/settings/.mcp.json-$DATE"
- [x] Move the "clone repos" stage of the setup script to after repos are selected, but before the skills, etc are generated.
- [x] Automatically add cloned repos to SELECTED_REPOS so they're included in generated skills/context.
- [x] Exclude this repository from all lists (that is, always exclude ai-workspace)
- [x] Add the migrate command to the start of the `./cb setup` script
- [x] If the repo list hasn't changed from last time it was updated, don't run the code for generating skills, integrated info files, etc. - skip it
- [x] Don't repeatedly fetch the repo list on each run of the setup.md script.
    - Keep a full repo list in file in the ./tmp folder, in, say, an all-cloudbeds-repos.txt file
    - If the "all-cloudbeds-repos.txt" file is less than 10 minutes old, don't pull the repo list again
    - The `./tmp/all-cloudbeds-repos.txt` file should be checked at the "Verifying repositories against cloudbeds GitHub org..." step, and that step skipped if it's less than 10 minutes old
        - Also do this check at the "Verifying repositories against cloudbeds GitHub org..." step
        - Do the check at the "Fetching org repo list from GitHub..." step too
- [x] Allow pointing to a separate directory elsewhere instead
    - `./cb migrate` should also provide a "point to locations" option (choose between "Migrate repos into workspace" and "Symlink to repos")
    - If "Symlink to repos" is selected:
        - Set this repo up so it points to another folder and finds the repos there instead, without moving them into this repo. ./repos becomes a symlink to the given folder.
        - DO NOT perform any migration actions outside the project directory
- [x] Ensure migrate calls the next step in cb setup
- [x] Exclude ai-workspace itself from selectable repos list
- [x] Rename project to ai-workspace everywhere it was referenced as cb-project-folder-ai
- [x] In the setup script, ask user if they want to add an advanced .claude status line, before just symlinking it.
    - [x] Don't allow it if the user already has a custom symlink file - instead state the file already exists and can't be symlinked to. In this scenario:
        - Give a "back up original and replace" option (which defaults to "N").
        - Copy the original to ~/tmp/statusline.sh (and create the ~/tmp folder if it doesn't exist)
        - Inform the user of where the original statusline.sh file was copied at the end of symlinking the new statusbar.sh file.
- [x] Add a fuzzy search box to the "Clone additional Cloudbeds repositories" repo selection too
    - [x] Exclude repos that are already pulled
- [x] Add automated repo pulling to the setup script, before the "Include repos in workspace" stage occurs...but after either the symlink or migrate option is selected
    - [x] Check that all of the following are present in the repos folder, and pull any that aren't [ALWAYS do this]:
        - [x] mfd
        - [x] mfd-common
        - [x] mfd-core
        - [x] mfd-translations
        - [x] mfd-common-permissions
        - [x] mfd-docker-frontend
        - [x] mfd-remotes
        - [x] mfd-modules
        - [x] mfd-root
    - [x] Test "automated repo pulling" functionality
- [x] Create action to display a repos list (attached to ./cb) - it should show each selected repo, and a one-liner description beside it of what the repo is.
- [x] Move all ./scripts/setup*.sh scripts into a ./scripts/setup folder. Modify all scripts (and EVERYTHING in the codebase) accordingly so everything still works.
- [x] In "Cloudbeds Workspace — Repo Migration Tool" - show that "Skip" is the default option [if content is already found in ./repos]. Otherwise, show "Symlink" as the default option
    - Truly make Symlink the default option in that scenario if it isn't already

---

2026-04-09
----------
- [x] Remove `setup-mcp` in ./cb (and remove the script itself)
- [x] Get it to generate an architecture diagram after repos are cloned, skills generated, etc.
    - Get the repo to read the architecture diagram on load.
- [x] Fix CLAUDE.md to account for the repo's dynamic nature (see [1] at bottom for prompt used)
- [x] Create an "integration-finder" agent that scans through codebases determining how they interact (see [2] at bottom for prompt used)
- [x] Add a set of curated subagents from an external location
    - [x] Add subagents from https://github.com/VoltAgent/awesome-claude-code-subagents
    - [x] Check ai-agents cloudbeds repo for mine-able agents.
    - [x] Trim and customize all generic agents pulled from other locations
- [x] Look into whether an AGENTS.md file is needed {answer: it isn't}
- [x] See if any existing skills would be better suited to being agents {answer: no}
- [x] Scan the codebase, see what other behaviours could be turned into agents {list generated, agents created}

-----------------------------------------------------------------------------
-----------------------------------------------------------------------------

THOUGHTS
========
- Create architecture diagram repository? Have it draw all the connections between repos

-----------------------------------------------------------------------------
-----------------------------------------------------------------------------

PROMPTS
=======

### [1] CLAUDE.md repair

[x] Fix CLAUDE.md
-   The main problem this codebase solves is how to use Claude Code with polyrepo setups - that is, how to make it aware of multiple separate codebases and work across multiple repos effectively.
    -   This includes (but isn't limited to):
        -   Allowing you to modify what codebases it examines on-the-fly
        -   Creating integrated information for it to consume about the interactions between the repositories
        -   Creating the actual structure for a multiple-repo workspace Claude Code can wrap
        -   Providing utilities to ease working with the selected repos, and with workspace itself
        -   Giving it a base of information it can use to figure out what codebases need to be changed to complete any given ticket
-   Generate it with it kept in mind that this is a DYNAMIC repository.
    -   The only default repos always present are mfd, mfd, mfd-common, mfd-core, mfd-translations, mfd-common-permissions, mfd-docker-frontend, mfd-remotes, mfd-modules, and mfd-root
    -   The rest are dynamically grabbed based on what the user selects from the list of repos in ./repos, and what the user opts to clone.
        -   DO NOT list information on the specific set of repos currently in ./repos in CLAUDE.md or README.md.
        -   This info gets grabbed from files in ./.claude, such as `.claude/local-repos.md`, `.claude/repo-details.md`, `.claude/repo-oneliners.txt`, `.claude/selected-repos.md`.
        -    `.claude/repo-details.md` exists, read it when you need details about a specific repository's architecture, commands, or conventions.
        -   Generated info also goes in .claude/integration-map
    -   The setup script is important. This is the order of operations it uses:
        1. maybe_migrate_repos
        2. setup_env
        3. check_dependencies
        4. clone_default_repos
        5. discover_repos
        6. verify_github_repos
        7. detect_backups
        8. load_previous_selections
        9. interactive_select "$mode"
        10. prompt_custom_repos "$mode"
        11. clone_additional_repos "$mode"
        12. integrate_cloned_repos
        13. generate_missing_claude_md
        14. generate_context_file
        15. generate_repo_list
        16. generate_skills
        17. generate_repo_details
        18. generate_repo_oneliners
        19. generate_integration_map
        20. setup_statusline
        -   Check the setup script for what each of those does, in ./setup.sh
-   The most important entry point file is ./cb
    -   Look at each command it provides
-   Also check the ./.gitignore file to see what's actually in this repo's scope.
-   Note that the repo is meant to ignore anything in the ./repos folder that isn't selected in .claude/selected-repos.text

### [2] integration-finder agent

[x] Create an "integration-finder" agent that scans through codebases looking for ways it interacts with other codebases.
-   This agent:
    -   Checks against the .claude/selected-repos.txt file, and only operates on those repos
    -   Determines what repos are monorepos, and what packages are present in each
    -   Checks and follow import statements (of all kinds) that point outside the codebase
    -   In Typescript and Javascript, looks at import and require statements pointing to @cloudbeds/*, and tries to find the codebases they're pointing to (the answer might be "somewhere in the existing repo, if it's a monorepo")
    -   Looks for API calls, determines where they're going, and tries to figure out what codebase they're pointing to
    -   Understands microfrontend architecture
    -   Understands monoliths (and knows that repos/mfd is the monolith)
    -   Knows that myfrontdesk-docker-local is where the frontend repos are launched
    -   Does anything else you think would make sense given what it's intended for. Tasks it will do include:
        -   Creating rough architecture diagrams that map out how the codebases interact
        -   Creating summary documents outlining interactions between codebases, including how each interaction occurs
        -   Explaining polyrepo architectures
        -   Understanding docker launching and of running projects locally in docker containers
        -   [Note: with all of those related skills it should ALWAYS include mfd, mfd-remotes, mfd-common, mfd-core, and mfd-docker-frontend - but maybe that's out of scope for an agent?]
-   Notes:
    -   If this should be a skill, make it a skill. But we don't want the action that will generate an integration from all of the codebases in the workspace to run in the main agent - it will consume the entire context window.
    -   Push back on this strategy for creating integrated information on the codebases if it doesn't make sense.
    -   In fact, before writing or modifying anything, determine if this approach makes sense, and if not, what to do instead.
    -   Remember: one of the main problem this repo is trying to solve is the difficulty of knowing what codebases to modify for various Jira tickets.