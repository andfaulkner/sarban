---
name: integration-finder
description: >
  Scan workspace repos and generate cross-repo integration map at .claude/integration-map/.
  Use when needing to understand how repos interact or map architecture.
argument-hint: "[repo1 repo2...] or --force"
---

# Integration Finder

Generates a persistent integration map documenting how all selected repos interact — package dependencies, shared-module configuration (such as Module Federation, when used), Docker services, API endpoints, and source-level imports.

Output is written to `.claude/integration-map/` (a README, markdown detail files for each topic the scan finds, and a JSON data file).

## Execution

1. Read the agent definition from `.claude/agents/integration-finder.md`
2. Spawn a general-purpose Agent with the agent file content as the task prompt
   - Pass through any user arguments via `$ARGUMENTS` (e.g., specific repo names or `--force`)
   - The agent prompt should include: "Arguments from user: {$ARGUMENTS}" appended after the agent instructions
   - The agent prompt should include: "Workspace root: <absolute path of the workspace root>" (use the actual cwd)
3. When the agent completes, report the summary it produces (files written, repos scanned, warnings)
