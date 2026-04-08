TODOS FOR REPO
==============

[ ] Get it to generate an architecture diagram after repos are cloned, skills generated, etc.
  - Get the repo to read the architecture diagram on load.

[x] Fix clone script

[x] Change "this may take a minute" to "This may take a few minutes" in the setup script
[x] Change "Backed up existing config to cloudbeds/tmp/mcp/settings/.mcp.json-$DATE" to "Moved existing config to cloudbeds/tmp/mcp/settings/.mcp.json-$DATE"

[x] Move the "clone repos" stage of the setup script to after repos are selected, but before the skills, etc are generated.
[x] Automatically add cloned repos to SELECTED_REPOS so they're included in generated skills/context.

[ ] Don't repeatedly fetch the repo list on each run of the setup.md script.
  - Keep a full repo list in file in the ./tmp folder, in, say, an all-cloudbeds-repos.txt file. Put the timestamp of the most recent known change beside each repo name
    - If the "all-cloudbeds-repos.txt" file is less than 15 minutes old, don't pull it again

[ ] Exclude this repository
  - Keep a full repo list in file in the ./tmp folder
    - If the "all-cloudbeds-repos.txt" file is less than 10 minutes old, don't pull it again

[ ] Rename project to cb-ai-workspace everywhere it was referenced as cb-project-folder-ai
[ ] Exclude cb-ai-workspace from selectable repos list

[ ] Ask user if they want to configure status line before just symlinking it



[ ] Fix skills so they're more useful
  - More emphasis on giving some direct info IN the skill, rather than telling it where to get info
    - Treat each skill as creating an actual expert on the repository, not as just a little summary of where to get the info

[ ] Try to create a script to automatically generate test reservations on an existing property
[ ] Create a script that lets you select from the properties in the Google spreadsheet to open in the browser: https://docs.google.com/spreadsheets/d/1NUOLw008mdzYAHb0-ZuMHeVi0LxvAm7v_BZIz8x1tno/edit?usp=sharing
[ ] Move all setup scripts into a scripts/setup folder. Change all scripts etc. that reference it accordingly.
[ ] Get rid of the Slack webhook concept

[ ] Try to automate creating test reservations with the chrome integration
[ ] See if you can get it to generate a script using ./repos/mcp
[ ] Chrome integration: automate test workflows
[ ] Try to automate creating test PBLs with the chrome integration
[ ] Try to automate localized UI testing of PBL with the chrome integration


---

TASKS
=====
## New scripts & features
[ ] Automated repo pulling:
    - [ ] Pull certain repos by default in the setup script:
        - [ ] mfd
        - [ ] mfd-common
        - [ ] mfd-core
        - [ ] mfd-translations
        - [ ] mfd-common-permissions
        - [ ] mfd-docker-frontend
        - [ ] mfd-remotes
        - [ ] mfd-modules
        - [ ] mfd-root
    - [ ] Allow selecting a set of fairly-common repos to pull
    - [ ] Add a fuzzy search box to the repo selection tool
        -  [ ] Exclude repos that are already pulled
[ ] Test "automated repo pulling" functionality
[ ] Add commit/PR capabilities to cb-git:
    - [ ] Make it possible to add and commit changes to the staging area from this script (for any of the changes shown, in any child repo)
    - [ ] Make it possible to create PRs from this script (for any of the changes shown, in any child repo)
        - [ ] Allow creating a PR in a child repo from the top level script, without having to cd into the child repo first (or anything along those lines)
        - [ ] Allow coordinating PRs across multiple repos at once
            - i.e. if a change affects multiple repos, make them in parallel
            - This often happens - to implement a specific fix or feature, a change will be required in, say, both mfd-common and mfd-folio, and 2 PRs will thus have to be created for it (one for each affected repo).
                -   It's not limited to 2 repos, it can involve changing any number of repos.
                -   Some features or fixes even involve changes in 6 or more repos (rare but it does happen)
            -   It should be possible for the script to create all of these PRs with a single command
[ ] Test reservation creation script
[ ] Automate Claude Code scraping test
[ ] See if any existing skills would be better suited to being agents
[ ] Scan the codebase, see what other behaviours could be turned into agents

## Skill migration
[ ] Consider what other generic experts can be moved into this folder from other repos, etc.

## IGNORE FOR NOW
[ ] Examine the Steven P & Nate AI scripts & info repo - see what you can grab

---

LOWEST PRIORITY FOR NOW
=======================
[ ] Create an agent that understands integration testing (using Puppeteer, etc, maybe?)
    - Note: Chrome integration confirmed as better alternative to Puppeteer (see investigation 10)

---

DONE
====
[x] Get rid of the .mcp.json file from git repo (but don't erase it)
[x] Clear unneeded folders and files from top level of repo
[x] Create list of possible investigations for building out the `cb-project-folder-ai` codebase/repo
    - Read the below list of potential experts, features, fixes, and investigations and investigate each one
    - Come up with a list of new investigations, prioritize them
    - Completed: docs/investigations/repo-bootstrap/00-next-steps-prioritization.md
[x] Create a list of potential experts to create for this repo container (for both setup and ongoing use)
    - Created plan, prioritized them
    - Completed: docs/investigations/repo-bootstrap/11-potential-experts.md
[x] Create a list of other potential features or scripts to create for this repo container (for both setup and ongoing use)
    - Created plan, prioritized them
    - Completed: docs/investigations/repo-bootstrap/12-potential-features-and-scripts.md
[x] Investigate what it would look like to get an "agent team" to work on this todo list
    - Created plan, tested it
    - Completed: docs/investigations/repo-bootstrap/06-agent-team-investigation.md
    - Result: Formal agent teams blocked by iTerm2 env issue; parallel subagents work equivalently and were used throughout
[x] Investigate the best file and folder structure for this repo
    - 3 separate agents created proposals (discoverability, modularity, portability)
    - Synthesis agent reviewed and created final proposal
    - Completed: docs/investigations/repo-bootstrap/08a, 08b, 08c (3 proposals) + 09 (synthesis)
    - Result: repos/, docs/, scratch/, tmp/ structure. Fully implemented and migrated.
[x] Test out the new /chrome integration
    - Can replace local manual testing, can replace Puppeteer MCP
    - Completed: docs/investigations/repo-bootstrap/10-chrome-integration-test.md
    - Result: Chrome integration is strictly better than Puppeteer for all current use cases
[x] Create a wizard in setup.sh for populating the .env file
    - Added `setup_env()`: prompts for each field, auto-detects git name/email and GitHub username
[x] Restructure the setup scripts (find a real home for them)
    - Moved all scripts from .claude/ to scripts/
    - Created top-level `cb` CLI as unified entry point
    - Renamed setup-local-context.sh to setup.sh
[x] Look for other potential actions to add to statusline.sh
    - Added session cost, lines changed (+N/-M), rate limit warning (>=70%)
[x] Ensure setup workflow script handles .mcp.json file (if it's not already present)
    - Already handled by `setup-mcp-config.sh` — creates from template, backs up before overwrite
[x] Statusline symlink setup in startup script
    - Added `setup_statusline()`: offers symlink + settings.json config via jq
[x] Create a nested package git handling script (cb-git)
    - Display: status, branches, changes across all selected repos + meta-repo
    - Operations: diff, pull, checkout, log, pr
    - Accessible via `./cb git <cmd>` or `./cb status`, `./cb changes`, etc.
[x] Move the other experts into this folder (out of payment-sdk-workspaces)
    - enrich-ticket: migrated, generalized for all Cloudbeds Jira projects
    - claude-expertise: already existed at top level with identical content
    - git-worktrees: rewrote as generic monorepo skill, added Claude Code worktree support
[x] INVESTIGATE: Do we want to create a top-level CLI tool?
    - Yes — created `./cb` as unified entry point with interactive selector and direct subcommands
    - Routes to: setup, setup-mcp, migrate, git (status/branches/changes/pull/diff/checkout/log/pr)
[x] Whitelist other top level files and directories needed in the repo
    - .gitignore updated with deny-all + whitelists for: CLAUDE.md, README.md, cb, scripts/, docs/, tests/, .claude/, package.json, tsconfig.json, vitest.config.ts
[x] Create a README.md
    - Created and rewritten: centered on setup script and dynamic repo model
[x] Test the write-standup-update command/skill
    - Completed: docs/investigations/repo-bootstrap/01-standup-skill-test-results.md
    - Result: Skills are well-architected; gh CLI sandbox limitation is environmental, not a bug
[x] INVESTIGATE: do we want to move all pulled repos here into a child "repos" folder?
    - Completed: 3 proposals + synthesis. YES — implemented.
    - All repos now in repos/. All paths updated system-wide including ~/.claude/, shell configs, ~/scripts/
    - Migration script created: scripts/migrate-repos.sh (with Docker-based test suite, 33 tests passing)
[x] Precede all code folders that are specific to this repo with `.`?
    - Decided: NO — docs/ and scripts/ are visible for discoverability. Only .claude/ stays dot-prefixed.


THOUGHTS
========
- Create architecture diagram repository? Have it draw all the connections between repos
