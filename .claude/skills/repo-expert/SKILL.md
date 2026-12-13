---
name: repo-expert
description: "Load context for any selected repo. Usage: /repo-expert <repo-name>. Reads the repo's CLAUDE.md and shows key info on demand instead of loading context for every repo at startup."
---

# Repo Expert

Load repo-specific context on demand.

## Usage

Invoke as `/repo-expert <repo-name>` where `<repo-name>` matches a repo listed in `.claude/selected-repos.txt` (usually a directory under `repos/`; repos living elsewhere are resolved through `.claude/selected-repo-paths.txt`).

## Instructions

1. Parse the repo name from `$ARGUMENTS` (trim whitespace, lowercase)
2. If no argument given, read `.claude/repo-oneliners.txt` and list all available repos with their one-line descriptions, then stop
3. Validate the repo exists in `.claude/selected-repos.txt`
4. Find the repo's folder, `<dir>`: its path in `.claude/selected-repo-paths.txt` (`<repo><TAB><path>`) when the file lists it, else `repos/<repo>/`
5. Read the repo's context in this order:
   a. `<dir>/CLAUDE.md` — primary source (coding standards, commands, architecture)
   b. If no CLAUDE.md exists, read `<dir>/README.md` instead
6. Also read the repo's entry from `.claude/repo-details.md` (search for the `## <repo>` heading)
7. Present a summary with:
   - **Directory**: `<dir>`
   - **Key commands** (extracted from CLAUDE.md or package.json scripts)
   - **Architecture overview** (first paragraph of architecture section)
   - **Essential rules** (coding standards, lint config)
8. For deeper context, point the user to:
   - `.claude/integration-map/` for cross-repo dependencies
   - `<dir>/.github/` for CI workflows
