---
paths:
  - '.claude/skills/**/*'
  - '.claude/agents/**/*'
  - '.claude/commands/**/*'
---

# Skill, Agent, and Command Creation

When asked to create, write, or modify a skill, agent, command, SKILL.md, or agent definition file, you MUST invoke the `/claude-expertise` skill FIRST before doing any work. This skill contains the authoritative reference for frontmatter fields, file structure, and conventions.

Do NOT rely on memory or general knowledge for skill/agent frontmatter — always load the skill to get the current specification.
