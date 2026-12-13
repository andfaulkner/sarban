---
name: claude-expertise
description: >
  MUST INVOKE when creating skills, agents, commands, or SKILL.md files.
  Expert on Claude Code CLI — skills, agents, hooks, MCP, settings, permissions, and prompting.
  TRIGGER when: the user asks to create a skill, create an agent, create a command, write a SKILL.md,
  write an agent file, configure hooks, set up MCP servers, manage permissions, or asks how Claude Code works.
when_to_use: >
  create a new skill, create a new agent, create a new command, write a skill, write an agent,
  write a SKILL.md, skill frontmatter, agent frontmatter, how do I configure Claude Code,
  Claude Code settings, CLAUDE.md, MCP servers, hooks, subagents, agent teams, prompting tips,
  memory management, best practices for Claude, allowed-tools, when_to_use, permissions
---

# Claude Code Expertise

This skill provides reference material for Claude Code — Anthropic's official
CLI for Claude — covering its configuration, customization, and best practices.
Use the contents below to help the user configure, extend, and get the most out
of Claude Code.

## Quick Reference

| Category     | Key Files/Commands                                              |
| ------------ | --------------------------------------------------------------- |
| **Config**   | `CLAUDE.md`, `.claude/settings.json`, `~/.claude/settings.json` |
| **Skills**   | `.claude/skills/*/SKILL.md`                                     |
| **Agents**   | `.claude/agents/*.md`                                           |
| **Commands** | `.claude/commands/*.md`                                         |
| **Hooks**    | `.claude/settings.json` → `hooks` field                         |
| **MCP**      | `claude mcp add/list/remove`, `.mcp.json`                       |
| **Memory**   | `/memory`, `~/.claude/projects/*/memory/`                       |

---

# Triggers

These include the following rough types of prompts or included text snippets:

- 'how do I configure Claude Code'
- 'create a new skill'
- 'create a new agent'
- 'create a new command'
- 'how does Claude Code work'
- 'Claude Code settings'
- 'CLAUDE.md'
- 'MCP servers'
- 'hooks'
- 'subagents'
- 'agent teams'
- 'prompting tips'
- 'memory management'
- 'best practices for Claude'

...but this is not a comprehensive list.

---

# Part 1: Core Concepts

## What is Claude Code?

Claude Code is Anthropic's official agentic CLI for Claude. It runs in the
terminal, understands your codebase, and helps with software engineering tasks
through natural conversation. Key capabilities:

- **Code editing**: Read, write, and edit files with intelligent context
  awareness
- **Terminal operations**: Run commands, manage git, execute tests
- **Web integration**: Fetch documentation, search the web
- **Tool ecosystem**: MCP servers, plugins, and custom integrations
- **Team coordination**: Subagents and agent teams for parallel work

## How Claude Code Works

1. **Context Loading**: Loads CLAUDE.md files, settings, MCP servers, and skills
   at startup
2. **Tool Execution**: Uses tools (Read, Write, Edit, Bash, Grep, Glob, etc.) to
   interact with the environment
3. **Memory**: Persists learnings across sessions via auto-memory and CLAUDE.md
   files
4. **Permissions**: Manages what actions require approval vs. run automatically

---

# Part 2: Configuration

## Settings Files

Claude Code uses a hierarchy of settings files:

| Scope       | Location                      | Purpose                                 |
| ----------- | ----------------------------- | --------------------------------------- |
| **Managed** | System paths (see below)      | Organization-wide policies              |
| **User**    | `~/.claude/settings.json`     | Personal preferences                    |
| **Project** | `.claude/settings.json`       | Team-shared project settings            |
| **Local**   | `.claude/settings.local.json` | Personal project overrides (gitignored) |

**Managed settings paths:**

- macOS: `/Library/Application Support/ClaudeCode/settings.json`
- Linux: `/etc/claude-code/settings.json`
- Windows: `C:\Program Files\ClaudeCode\settings.json`

### Common Settings

```json
{
  "model": "sonnet", // Default model: "sonnet", "opus", "haiku"
  "permissions": {
    "allow": ["Bash(git *)"], // Auto-approve these tools
    "deny": ["Bash(rm -rf *)"] // Always block these
  },
  "env": {
    "SOME_VAR": "value" // Environment variables
  },
  "hooks": {
    /* see Hooks section */
  },
  "agents": {
    /* see Agents section */
  },
  "autoMemoryEnabled": true, // Enable auto-memory
  "teammateMode": "in-process" // Agent teams display mode
}
```

### Permission Rule Syntax

Permissions use pattern matching:

```json
{
  "permissions": {
    "allow": [
      "Read", // Allow all Read operations
      "Bash(git *)", // Allow git commands
      "Bash(npm test)", // Allow specific command
      "Edit(src/**/*.ts)" // Allow editing TypeScript files
    ],
    "deny": [
      "Bash(rm -rf *)", // Block dangerous commands
      "Write(*.env)" // Block writing env files
    ]
  }
}
```

## CLAUDE.md Memory Files

CLAUDE.md files provide persistent instructions to Claude. They're loaded in
this order (later takes precedence):

1. **Managed policy**: System-wide CLAUDE.md
2. **User**: `~/.claude/CLAUDE.md`
3. **Project**: `./CLAUDE.md` or `./.claude/CLAUDE.md`
4. **Local**: `./CLAUDE.local.md` (gitignored)
5. **Rules**: `./.claude/rules/*.md`

### Best Practices for CLAUDE.md

```markdown
# Project: My App

## Build Commands

- `npm run build` - Production build
- `npm test` - Run tests
- `npm run lint` - Lint code

## Code Conventions

- Use TypeScript strict mode
- Prefer `type` over `interface`
- Use named exports

## Architecture

- src/components/ - React components
- src/hooks/ - Custom hooks
- src/utils/ - Utility functions

## Important Notes

- Always run tests before committing
- Use conventional commits format
```

### Importing Files in CLAUDE.md

Use `@path/to/file` syntax to import other files:

```markdown
See @README.md for project overview. Follow @docs/coding-standards.md for style
guidelines. Personal preferences: @~/.claude/my-prefs.md
```

### Modular Rules with `.claude/rules/`

Organize instructions into focused files:

```
.claude/rules/
├── code-style.md      # Code style guidelines
├── testing.md         # Testing conventions
├── security.md        # Security requirements
└── frontend/
    ├── react.md       # React-specific rules
    └── styles.md      # CSS/styling rules
```

#### Path-Specific Rules

Use YAML frontmatter to scope rules to specific files:

```markdown
---
paths:
  - 'src/api/**/*.ts'
  - 'src/services/**/*.ts'
---

# API Development Rules

- All endpoints must include input validation
- Use standard error response format
```

---

# Part 3: Skills (Slash Commands)

Skills are reusable prompts invoked via `/skill-name`. They're discovered from
`.claude/skills/*/SKILL.md`.

## Skill File Structure

```markdown
---
name: my-skill
description: >
  Brief description of what this skill does.
  TRIGGER when: user asks to do X, Y, or Z.
when_to_use: >
  keyword that should invoke this skill, another trigger phrase,
  additional context about when Claude should auto-invoke this
---

# Skill Instructions

Your detailed instructions for Claude when this skill is invoked.

## What to Do

1. First step
2. Second step

## Important Notes

- Note 1
- Note 2
```

## Skill Frontmatter Options

| Field                      | Required    | Description                                                         |
| -------------------------- | ----------- | ------------------------------------------------------------------- |
| `name`                     | No          | Display name (used as `/name`); defaults to directory name.         |
|                            |             | Lowercase letters, numbers, hyphens only; max 64 chars              |
| `description`              | Recommended | What the skill does and when to use it; Claude uses this to         |
|                            |             | decide when to auto-invoke. Capped at 1,536 chars w/ `when_to_use` |
| `when_to_use`              | No          | Additional trigger phrases/context appended to description;         |
|                            |             | counts toward the 1,536-character cap                               |
| `argument-hint`            | No          | Hint shown during autocomplete (e.g. `[filename] [format]`)        |
| `arguments`                | No          | Named positional arguments for `$name` substitution.                |
|                            |             | Accepts space-separated string or YAML list                         |
| `allowed-tools`            | No          | Tools pre-approved (no permission prompt) when skill is active.     |
|                            |             | Accepts space-separated string or YAML list                         |
| `model`                    | No          | Override model (same values as `/model`, or `inherit`).             |
|                            |             | Applies for current turn only; session model resumes next prompt    |
| `effort`                   | No          | Effort level: `low`, `medium`, `high`, `xhigh`, `max`              |
| `disable-model-invocation` | No          | Set true to prevent Claude from auto-invoking; also prevents        |
|                            |             | preloading into subagents. Default: `false`                         |
| `user-invocable`           | No          | Set false to hide from `/` menu. Default: `true`                    |
| `context`                  | No          | Set to `fork` to run in a forked subagent context                   |
| `agent`                    | No          | Subagent type to use when `context: fork` is set                    |
| `hooks`                    | No          | Hooks scoped to this skill's lifecycle                              |
| `paths`                    | No          | Glob patterns limiting when skill is auto-activated.                |
|                            |             | Accepts comma-separated string or YAML list                         |
| `shell`                    | No          | Shell for `!command` blocks (`bash` or `powershell`)                |

## Example Skills

### Code Review Skill

```markdown
---
name: review
description: Perform a thorough code review of staged changes
when_to_use: review my code, code review, check my changes
---

# Code Review

Review the staged changes for:

1. **Correctness**: Logic errors, edge cases
2. **Security**: Vulnerabilities, input validation
3. **Performance**: Inefficiencies, memory leaks
4. **Style**: Naming, formatting, conventions
5. **Tests**: Coverage, edge cases

Run `git diff --staged` to see changes, then provide feedback.
```

### Commit Skill

```markdown
---
name: commit
description: Create a well-formatted commit for staged changes
when_to_use: commit my changes, create a commit, git commit
---

# Create Commit

1. Run `git diff --staged` to see changes
2. Draft a commit message following conventional commits:
   - `feat:` for new features
   - `fix:` for bug fixes
   - `docs:` for documentation
   - `refactor:` for refactoring
   - `test:` for tests
3. Create the commit with the drafted message
```

---

# Part 4: Subagents

Subagents are specialized Claude instances that run within your session. They
have their own context window and tools.

## Agent File Structure

Agent files are markdown files in `.claude/agents/`:

```markdown
---
name: my-agent
description: When and why to use this agent
tools: Read, Write, Edit, Bash, Grep, Glob
model: inherit
---

# Agent Instructions

Detailed instructions for the agent's behavior.

## Responsibilities

1. First responsibility
2. Second responsibility

## When to Use

- Scenario 1
- Scenario 2
```

## Agent Frontmatter Options

| Field             | Required | Description                             |
| ----------------- | -------- | --------------------------------------- |
| `name`            | Yes      | Agent identifier                        |
| `description`     | Yes      | Description shown in agent list         |
| `tools`           | No       | Comma-separated list of allowed tools   |
| `disallowedTools` | No       | Tools to explicitly deny                |
| `model`           | No       | `sonnet`, `opus`, `haiku`, or `inherit` |
| `skills`          | No       | Skills to preload                       |
| `mcpServers`      | No       | MCP servers for this agent              |
| `maxTurns`        | No       | Maximum agentic turns                   |

## Built-in Subagents

| Agent             | Purpose                      |
| ----------------- | ---------------------------- |
| `Explore`         | Fast codebase exploration    |
| `Plan`            | Design implementation plans  |
| `Bash`            | Command execution specialist |
| `general-purpose` | Multi-step research tasks    |

## Using the Task Tool

The main agent spawns subagents via the Task tool:

```
Use the Task tool with subagent_type="my-agent" to handle this task.
```

## Restricting Subagent Access

Control which subagents can be spawned:

```json
{
  "permissions": {
    "allow": ["Task(Explore)", "Task(Plan)"],
    "deny": ["Task(dangerous-agent)"]
  }
}
```

---

# Part 5: Agent Teams (Experimental)

Agent teams coordinate multiple Claude Code instances working in parallel.
Enable with:

```json
{
  "env": {
    "CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS": "1"
  }
}
```

## When to Use Agent Teams

- Research tasks with multiple angles
- Independent feature development
- Debugging with competing hypotheses
- Cross-layer changes (frontend, backend, tests)

## Agent Teams vs Subagents

| Feature       | Subagents                            | Agent Teams                         |
| ------------- | ------------------------------------ | ----------------------------------- |
| Context       | Own window, results return to caller | Own window, fully independent       |
| Communication | Report back to main only             | Direct peer-to-peer messaging       |
| Coordination  | Main agent manages all               | Shared task list, self-coordination |
| Best for      | Focused tasks                        | Complex collaborative work          |

## Starting a Team

```
Create an agent team with 3 teammates:
- One for frontend changes
- One for backend changes
- One for tests
```

## Display Modes

- **In-process**: All in one terminal, use Shift+Down to cycle
- **Split panes**: Each teammate in own pane (requires tmux/iTerm2)

Configure with `teammateMode` in settings or `--teammate-mode` flag.

---

# Part 6: Hooks

Hooks automate workflows by running shell commands in response to Claude Code
events.

## Hook Configuration

Add hooks to settings.json:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash(npm test)",
        "command": "echo 'Running tests...'"
      }
    ],
    "PostToolUse": [
      {
        "matcher": "Edit(*)",
        "command": "./scripts/format.sh $CLAUDE_FILE_PATH"
      }
    ]
  }
}
```

## Hook Events

| Event           | When                  | Environment Variables                    |
| --------------- | --------------------- | ---------------------------------------- |
| `PreToolUse`    | Before tool execution | `TOOL_NAME`, `TOOL_INPUT`                |
| `PostToolUse`   | After tool execution  | `TOOL_NAME`, `TOOL_INPUT`, `TOOL_OUTPUT` |
| `Notification`  | On notifications      | `TITLE`, `MESSAGE`                       |
| `Stop`          | When Claude stops     | `STOP_REASON`                            |
| `SubagentStop`  | When subagent stops   | `AGENT_ID`, `RESULT`                     |
| `TeammateIdle`  | Teammate going idle   | `TEAMMATE_ID`                            |
| `TaskCompleted` | Task marked complete  | `TASK_ID`, `TASK_SUBJECT`                |

## Hook Matchers

```json
{
  "matcher": "Bash(git *)", // Match git commands
  "matcher": "Edit(src/**/*.ts)", // Match TypeScript edits
  "matcher": "Write", // Match all writes
  "matcher": "*" // Match everything
}
```

## Hook Exit Codes

- `0`: Success, continue normally
- `1`: Error, stop operation
- `2`: Feedback, send output back to Claude and continue

## Example: Auto-Format on Edit

```json
{
  "hooks": {
    "PostToolUse": [
      {
        "matcher": "Edit(*.ts)",
        "command": "npx prettier --write $CLAUDE_FILE_PATH"
      }
    ]
  }
}
```

---

# Part 7: MCP (Model Context Protocol)

MCP connects Claude Code to external tools and data sources.

## Adding MCP Servers

```bash
# HTTP server (recommended)
claude mcp add --transport http example https://mcp.example.com

# SSE server
claude mcp add --transport sse asana https://mcp.asana.com/sse

# Stdio server (local)
claude mcp add --transport stdio db -- npx -y @bytebase/dbhub
```

## MCP Server Scopes

| Scope     | Storage                         | Use Case                        |
| --------- | ------------------------------- | ------------------------------- |
| `local`   | `~/.claude.json` (project path) | Personal, current project       |
| `project` | `.mcp.json`                     | Team-shared, version controlled |
| `user`    | `~/.claude.json`                | Personal, all projects          |

```bash
claude mcp add --scope project myserver https://example.com/mcp
```

## Managing MCP Servers

```bash
claude mcp list              # List all servers
claude mcp get github        # Get server details
claude mcp remove github     # Remove server
/mcp                         # In-session management
```

## Project MCP Configuration (.mcp.json)

```json
{
  "mcpServers": {
    "database": {
      "type": "http",
      "url": "https://mcp.example.com/db",
      "headers": {
        "Authorization": "Bearer ${DB_TOKEN}"
      }
    },
    "local-server": {
      "type": "stdio",
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem"],
      "env": {
        "ROOT_PATH": "${PROJECT_ROOT}"
      }
    }
  }
}
```

## Authentication

Many MCP servers require OAuth. Use `/mcp` in Claude Code to authenticate:

```
> /mcp
# Select server and follow browser login flow
```

---

# Part 8: Memory Management

## Memory Types

| Type                  | Location                       | Loaded          | Purpose                  |
| --------------------- | ------------------------------ | --------------- | ------------------------ |
| **Auto memory**       | `~/.claude/projects/*/memory/` | First 200 lines | Claude's automatic notes |
| **User CLAUDE.md**    | `~/.claude/CLAUDE.md`          | Full            | Personal preferences     |
| **Project CLAUDE.md** | `./CLAUDE.md`                  | Full            | Team instructions        |
| **Local CLAUDE.md**   | `./CLAUDE.local.md`            | Full            | Personal project prefs   |
| **Rules**             | `.claude/rules/*.md`           | On demand       | Modular instructions     |

## Auto Memory

Claude automatically saves learnings:

- Project patterns and commands
- Debugging insights
- Architecture notes
- Your preferences

### Managing Auto Memory

```bash
/memory              # Open memory editor
```

Or disable in settings:

```json
{ "autoMemoryEnabled": false }
```

Or via environment:

```bash
export CLAUDE_CODE_DISABLE_AUTO_MEMORY=1
```

## Prompt Caching

Claude Code caches large context segments for efficiency. Long CLAUDE.md files
and static context benefit from caching.

## Context Windows

Claude has finite context. For large codebases:

- Use focused file reads instead of loading everything
- Let subagents handle exploration
- Break large tasks into smaller pieces
- Auto-compaction summarizes long conversations

---

# Part 9: CLI Reference

## Common Commands

| Command             | Description                  |
| ------------------- | ---------------------------- |
| `claude`            | Start interactive session    |
| `claude "query"`    | Start with initial prompt    |
| `claude -p "query"` | Print mode (non-interactive) |
| `claude -c`         | Continue last conversation   |
| `claude -r "name"`  | Resume named session         |
| `claude update`     | Update Claude Code           |
| `claude agents`     | List configured agents       |
| `claude mcp`        | Manage MCP servers           |

## Key Flags

| Flag                             | Description                 |
| -------------------------------- | --------------------------- |
| `--model sonnet/opus/haiku`      | Override model              |
| `--permission-mode plan`         | Start in plan mode          |
| `--dangerously-skip-permissions` | Skip all permission prompts |
| `--allowedTools "Bash,Read"`     | Restrict available tools    |
| `--system-prompt "text"`         | Replace system prompt       |
| `--append-system-prompt "text"`  | Add to system prompt        |
| `--add-dir ../other`             | Add working directories     |
| `--worktree feature`             | Use git worktree            |
| `--verbose`                      | Enable verbose logging      |
| `--debug "api,mcp"`              | Enable debug output         |

## Print Mode (SDK Mode)

For programmatic use:

```bash
# Basic query
claude -p "Explain this function"

# Piped input
cat file.ts | claude -p "Review this code"

# JSON output
claude -p "List files" --output-format json

# With budget limit
claude -p --max-budget-usd 5.00 "Complex task"
```

## Session Management

```bash
# Name current session
> /session auth-refactor

# Resume by name
claude -r auth-refactor

# Fork a session
claude --resume abc123 --fork-session
```

---

# Part 10: Prompting Best Practices

## Be Specific

Instead of: "Make it better" Say: "Refactor this function to use async/await and
add error handling"

## Provide Context

Instead of: "Fix the bug" Say: "The login form submits but shows no error when
credentials are invalid. Fix src/auth/login.ts"

## Break Down Complex Tasks

Instead of: "Build a REST API" Say:

1. "Create the Express server structure in src/server.ts"
2. "Add the /users endpoint with GET and POST"
3. "Add input validation using zod"

## Use Plan Mode for Large Tasks

Start with `--permission-mode plan` to design before implementing.

## Leverage Skills

Create reusable skills for common workflows:

- `/review` for code review
- `/commit` for commits
- `/test` for running tests

## Use Subagents for Research

Spawn Explore agents for codebase investigation to preserve main context.

## Hallucination Reduction

- Ask Claude to read files before suggesting changes
- Request verification: "Confirm this function exists before modifying it"
- Use specific file paths: "Edit src/utils/auth.ts:45"

---

# Part 11: This Workspace's Claude Code Setup

This section describes the Claude Code customizations that ship with the
Sarban polyrepo workspace. Your own copy may add or remove pieces.

---

## Where Things Live

| Path | What it holds |
|------|---------------|
| `CLAUDE.md` | Workspace guidance: what the repo is, key commands, git workflow |
| `.claude/rules/*.md` | Focused rules (docs layout, commit format, plain English, worktrees, etc.) |
| `.claude/agents/*.md` | Specialist subagents (see below) |
| `.claude/skills/*/SKILL.md` | Skills invoked with `/skill-name` |
| `.claude/settings.json` | Shared permissions, hooks and MCP settings |
| `.claude/settings.local.json` | Personal overrides (gitignored, generated by setup) |
| `.claude/selected-repos.txt`, `repo-details.md`, `integration-map/` | Generated repo context; read these instead of assuming a repo set |

Run `./sb setup` to choose repos and regenerate the context files.

---

## Workspace Agents

Located in `.claude/agents/`. They describe a generic polyrepo ecosystem and
read the generated context files for specifics. `.claude/agent-sources.md`
records where each one came from.

| Agent | Use for |
|-------|---------|
| `code-reviewer` | Backend and frontend code reviews |
| `debugger` | Bugs and stack traces across repos |
| `docker-expert` | Docker Compose local development |
| `frontend-developer` | Frontend build tooling and micro-frontend integration |
| `react-specialist` | React components, hooks, state management |
| `typescript-pro` | TypeScript types, generics, cross-repo type sharing |
| `php-pro` | PHP backends (Symfony, Laravel, others) |
| `sql-pro` | SQL query and schema work |
| `test-automator` | Automated tests (Jest, PHPUnit, Vitest, etc.) |
| `refactoring-specialist` | Refactoring and modernization |
| `performance-engineer` | Performance bottlenecks |
| `security-auditor` | Read-only security audits |
| `integration-finder` | Builds `.claude/integration-map/` |
| `skill-author` | Creates new skills, agents and commands |

---

## Workspace Skills

Located in `.claude/skills/`. Invoke with `/skill-name`. Groups:

- **Git and PRs**: `commit`, `create-pr`, `git-worktrees`, `git-wrap-changes`,
  `fix-pr-checks`, `fix-pr-loop`, `review-pr`, `review-pr-and-fix-loop`,
  `dispatch-comment-fix`
- **Tickets and planning**: `implement-ticket`, `feature-chain`,
  `jira-comment`, `my-jira-tickets`, `my-github-prs`, `what-next`
- **Standups and Slack**: `write-standup-info`, `write-standup-info-async`,
  `slack-catchup`, `post-pr-to-channel`
- **Workspace tooling**: `create-chain`, `rename-job`, `repo-expert`,
  `integration-finder`, `glossary-search`, `glossary-add`, `pinchtab`,
  `scrape-site`, `curses-tui`, `verify-tui`
- **Meta**: `claude-expertise` (this skill)

---

## Creating New Claude Code Extensions

Always load this skill first (the `.claude/rules/skill-creation.md` rule
requires it).

### Creating a New Agent

1. Use the `skill-author` agent, or create the file by hand
2. Place it in `.claude/agents/agent-name.md`
3. Include frontmatter: name, description, tools, model
4. Follow patterns from existing agents (read the generated context files
   instead of hardcoding repo details)

### Creating a New Skill

1. Create `.claude/skills/skill-name/SKILL.md`
2. Include frontmatter: `name`, `description`, and `when_to_use` if useful
3. Put deterministic work in a script next to the skill (`scripts/`) and keep
   the SKILL.md focused on the judgment steps
4. Keep examples generic: no company names, ticket keys or user IDs

### Creating a New Command

1. Place a markdown file in `.claude/commands/command-name.md`
2. Include frontmatter: description, allowed-tools
3. Add instructions for Claude to follow

---

# Part 12: Troubleshooting

## Common Issues

### "Tool not available" or missing tools

- Check `--tools` flag isn't restricting tools
- Verify `disallowedTools` in settings
- MCP servers may not be connected

### MCP server connection issues

- Run `/mcp` to check status
- Try `claude mcp get <name>` for details
- Check network connectivity
- For stdio servers, verify command path

### Permission prompts too frequent

- Add patterns to `permissions.allow` in settings
- Use `--allowedTools` flag

### Context too long errors

- Enable auto-compaction (default)
- Break work into smaller tasks
- Use subagents for exploration

### Hooks not running

- Check hook syntax in settings.json
- Verify matcher patterns
- Test command standalone first

### Agent team issues

- Ensure `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1`
- For split panes, install tmux or use iTerm2
- Clean up teams before starting new ones

## Debug Mode

```bash
# Enable all debugging
claude --debug

# Specific categories
claude --debug "api,mcp,hooks"

# Exclude categories
claude --debug "!statsig,!file"
```

## Verbose Mode

```bash
claude --verbose  # Full turn-by-turn output
```

---

# Part 13: Extended Thinking & Advanced Features

## Extended Thinking

For complex reasoning tasks, Claude can use extended thinking with
`claude-sonnet-4-6` or `opus` models. This provides a visible thinking process
before the response.

## Adaptive Thinking

Claude adjusts thinking depth based on task complexity. Simple tasks get quick
responses; complex tasks get deeper analysis.

## Structured Outputs

For programmatic use, get validated JSON:

```bash
claude -p --json-schema '{"type":"object","properties":{"files":{"type":"array"}}}' "List all TypeScript files"
```

## Sandboxing

Claude Code supports Docker sandboxing for untrusted code execution:

```bash
claude --sandbox docker "Run this potentially dangerous script"
```

---

# Official Documentation

For the latest information, consult:

- **Claude Code Docs**: https://code.claude.com/docs
- **Full Index**: https://code.claude.com/docs/llms.txt
- **Claude Platform**: https://platform.claude.com/docs
- **MCP Protocol**: https://modelcontextprotocol.io

---

When helping users with Claude Code:

1. Reference specific documentation sections
2. Provide concrete examples
3. Suggest best practices
4. Offer troubleshooting steps when issues arise
5. Point to official docs for latest information
