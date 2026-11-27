# Sources of agents in ./.claude/agents

| Agent File [1]             | Source [2]                                                 |
| -------------------------- | ---------------------------------------------------------- |
| code-reviewer.md           | CUSTOMIZED from VoltAgent/awesome-claude-code-subagents    |
| debugger.md                | CUSTOMIZED from VoltAgent/awesome-claude-code-subagents    |
| docker-expert.md           | CUSTOMIZED from VoltAgent/awesome-claude-code-subagents    |
| frontend-developer.md      | CUSTOMIZED from VoltAgent/awesome-claude-code-subagents    |
| integration-finder.md      | CUSTOM                                                     |
| performance-engineer.md    | CUSTOMIZED from VoltAgent/awesome-claude-code-subagents    |
| php-pro.md                 | CUSTOMIZED from VoltAgent/awesome-claude-code-subagents    |
| react-specialist.md        | CUSTOMIZED from VoltAgent/awesome-claude-code-subagents    |
| refactoring-specialist.md  | CUSTOMIZED from VoltAgent/awesome-claude-code-subagents    |
| security-auditor.md        | CUSTOMIZED from VoltAgent/awesome-claude-code-subagents    |
| sql-pro.md                 | CUSTOMIZED from VoltAgent/awesome-claude-code-subagents    |
| test-automator.md          | CUSTOMIZED from VoltAgent/awesome-claude-code-subagents    |
| typescript-pro.md          | CUSTOMIZED from VoltAgent/awesome-claude-code-subagents    |

[1] Agent File: The name of the agent file located in the ./.claude/agents directory.
[2] Source: Original source. "CUSTOM" = written for this workspace. "CUSTOMIZED from ..." = originally from the source, then rewritten to describe a generic polyrepo ecosystem (backend and frontend repos, shared libraries, Docker Compose local dev).

## Customization Notes

Each agent was trimmed from a larger generic set and rewritten to:
- Describe a generic polyrepo ecosystem instead of one company's stack
- Point to the generated context files (`.claude/repo-details.md`, `.claude/integration-map/`) instead of hardcoding repo names, paths and ports
- Cover common stacks (PHP frameworks, React, TypeScript, SQL databases, Docker Compose) without assuming one

Original generic agents sourced from: https://github.com/VoltAgent/awesome-claude-code-subagents
