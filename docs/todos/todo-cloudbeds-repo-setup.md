----

TODOS FOR REPO
==============

--------------------------------------------------------

INVESTIGATE
===========
For now, place all investigations in the .cb-docs/investigations folder

Investigate the following and create a document for each one in the .cb-docs/investigations folder:

- [ ] Create list of possible investigations for building out the `cb-project-folder-ai` codebase/repo (i.e. the content of the `~/projects/cloudbeds/**` folder)
    - [ ] Read the below list of potential experts, features, fixes, and investigations and investigate each one to understand what it would take to create them, how useful they would be, etc.
    - [ ] Come up with a list of new investigations to do based on this list and your own thinking
    - [ ] Prioritize the investigations
    - [ ] Output a document listing the investigations and their prioritization

- [ ] Create a list of potential experts to create for this repo container (for both setup and ongoing use)
    - [ ] Create a plan for how to create them, and in what order
    - [ ] Prioritize them
    - [ ] Output a plan document listing them and the plan for creating them 

- [ ] Create a list of other potential features or scripts to create for this repo container (for both setup and ongoing use)
    - [ ] Create a plan for how to create them, and in what order
    - [ ] Prioritize them
    - [ ] Output a plan document listing them and the plan for creating them

- [ ] Investigate what it would look like to get an "agent team" to work on this todo list
    - [ ] Create a plan outlining how you'd set this up
    - [ ] Decide whether it's the right approach
    - [ ] Test it out if it seems like a good idea
    - [ ] If it works well, implement it for real and have the agent team work through the todo list

- [ ] Investigate the best file and folder structure for this repo
    - [ ] Determine what folders and files you want to have at the top level, and what their purposes are
        - [ ] Have 3 separate agents create proposals for this. Put the proposals in a .cb-docs/investigations/codebase-folder-structure folder, with each as a separate document. For each proposal:
            - [ ] Consider each of the following when creating the proposal, and how any proposed structure would affect each of these:
                - [ ] long-term maintainability and scalability of the structure
                - [ ] ease of use and navigation for developers working in the repo
                - [ ] discoverability of important files and features in the repo
                - [ ] the organization and management of the codebase as it grows and evolves over time
                - [ ] the integration of new features and experts into the repo in the future
                - [ ] the ability to modularize and separate concerns within the polyrepo
                - [ ] the ability to collaborate and coordinate work across multiple developers and teams working in the child repos 
                - [ ] whether it allows this repo to be reused across multiple developers' computers, or if it will lock it down to the specific computer it's set up on (i.e. if it relies heavily on absolute paths, etc.)
            - [ ] Clearly outline the chosen structure
            - [ ] Clearly outline the reasoning behind the chosen structure
            - [ ] Clearly outline the benefits of the chosen structure, and how it addresses the above considerations
            - [ ] Clearly outline the potential drawbacks of the chosen structure, and how to mitigate them
        - [ ] Have a separate agent come together and review the 3 proposals, compare them, and create a final proposed structure based on the 3 proposals
 
    - [ ] Determine what files you want to have at the top level, and what their purposes are
    - [ ] Come up with an alternate plan for what folders 
    - [ ] Create a plan for how to structure the folders and files in the repo, and how to use them
    - [ ] Create a plan document on how to structure the folders and files 

----

BIG BIG BIG
===========
- [ ] Test out the new /chrome integration
    - [ ] See if it can replace local manual testing
    - [ ] See if it can be used for automated testing of a sort
    - [ ] See if you can replace Puppeteer MCP as Claude Code's favoured way to work with browser pages
    - [ ] Try to automate creating test PBLs with the chrome integration
        - [ ] Try to automate localized UI testing of PBL with the chrome integration 
    - [ ] Try to automate creating test reservations with the chrome integration

---

TASKS
=====
## Setup & config scripts
- [ ] Create a wizard in the setup-local-context.sh file for populating the .env file
- [ ] Restructure the setup scripts (find a real home for them)
- [ ] Look for other potential actions to add to statusline.sh
- [ ] Ensure setup workflow script handles .mcp.json file (if it's not already present)
    - [ ] Have the setup workflow script create .mcp.json if it's not present
    - [ ] Get the script to populate it in some way - maybe by trying to add the required mcps for the project within the script?
- [ ] Think about having the startup script give the option to symlink to the statusline.sh file to the global location (maybe? Or something like that?). 
    - [ ] Investigate if this is a good idea
    - [ ] Implement it if it's a good idea

## New scripts & features
- [ ] Create a nested package git handling script (or utility):
    - [ ] Make it possible to display:
        - [ ] all git changes in all child repos currently listed in cloudbeds/.claude/selected-repos.txt
        - [ ] all git changes in the current project (i.e. the cloudbeds folder itself)
    - [ ] Make it possible to add and commit changes to the staging area from this script (for any of the changes shown, in any child repo)
    - [ ] Make it possible to create PRs from this script (for any of the changes shown, in any child repo)
        - [ ] Allow creating a PR in a child repo from the top level script, without having to cd into the child repo first (or anythign along those lines
        - [ ] Allow coordinating PRs across multiple repos at once
            - i.e. if a change affects multiple repos, make them in parallel
            - This often happens - to implement a specific fix or feature, a change will be required in, say, both mfd-common and mfd-folio, and 2 PRs will thus have to be created for it (one for each affected repo).
                -   It's not limited to 2 repos, it can involve changing any number of repos.
                -   Some features or fixes even involve changes in 6 or more repos (rare but it does happen)
            -   It should be possible for the script to create all of these PRs with a single command
- [ ] Make it possible to do other git things you can think of from this script (for any of the repos shown) 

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

- [ ] INVESTIGATE: Do we want to create a top-level CLI tool for working with this repo container, the setup script, etc.?
    - [ ] Decide if it's a good approach
    - [ ] If a CLI tool is a good idea: Make it directly executable
    - [ ] If a CLI tool is a good idea: Have it act as the centralized point for interacting with this applicatio

- [ ] Consider what other generic experts can be moved into this folder from other repos, etc.

- [ ] Whitelist other top level files and directories needed in the repo

- [ ] Create a README.md

## Testing
- [ ] Test the write-standup-update command/skill

---

CONSIDER
========
- [ ] INVESTIGATE: do we want to move all pulled repos here into a child "repos" folder?
    - [ ] CLAUDE: CREATE A PROS AND CONS LIST FOR THIS IDEA
        - Starting point:
            - PROBLEMS:
                - May cause issues with relative paths in the code
                - Loss of Claude Code memory attached to repo paths (unless ~/.claude content is modified) 
                - Will cause issue with skills in the /cloudbeds/ repo folder referencing the wrong place
                    - it'd need changing
- [ ] Precede all code folders that are specific to this repo with `.`? That is, instead of ~docs/~, ~.docs/`

## IGNORE FOR NOW
- [ ] Examine the Steven P & Nate AI scripts & info repo - see what you can grab

---

LOWEST PRIORITY FOR NOW
=======================
- [ ] Create an agent that understands integration testing (using Puppeteer, etc, maybe?)

---

DONE
====
- [x] Get rid of the .mcp.json file from git repo (but don't erase it)
- [x] Clear unneeded folders and files from top level of repo
