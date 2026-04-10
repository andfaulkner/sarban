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
[2] Source: Original source. "CUSTOM" = written for this workspace. "CUSTOMIZED from ..." = originally from the source, then tailored with Cloudbeds MFD ecosystem context (PHP/Symfony backend, React MFE frontends, Webpack Module Federation, Docker Compose local dev).

## Customization Notes (2026-04-10)

Trimmed from 58 generic agents to 13 Cloudbeds-relevant agents. Each retained agent was rewritten with:
- Cloudbeds MFD architecture context (polyrepo, Module Federation, mfd-common shared layer)
- Specific tech stack references (Symfony, Doctrine, React Query, rspack, Jest/RTL, PHPUnit)
- Repo structure awareness (repos/, federation remotes, Docker Compose services)
- Removed generic content for irrelevant technologies (Vue, Angular, Next.js, Laravel, Spring Boot, etc.)

Original generic agents sourced from: https://github.com/VoltAgent/awesome-claude-code-subagents
