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
claude mcp add --transport http stripe https://mcp.stripe.com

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

# Part 11: This Project's Claude Code Setup

This section documents the specific Claude Code customizations configured in the
`payment-sdk-workspaces` monorepo.

---

## Project Settings (`.claude/settings.json`)

### Key Configuration

```json
{
  "outputStyle": "Explanatory",
  "autoMemoryEnabled": false,
  "enableAllProjectMcpServers": true,
  "enabledMcpjsonServers": ["puppeteer"],
  "env": {
    "CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS": "1"
  }
}
```

### Output Style

This project uses **Explanatory** output style, which means Claude provides
educational insights with `★ Insight` boxes before/after code changes.

### Agent Teams Enabled

Agent teams are enabled via the `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS` env var,
allowing multi-agent collaboration for complex tasks.

### Auto-Format Hook

Files are auto-formatted after edits via a PostToolUse hook:

```json
{
  "hooks": {
    "PostToolUse": [
      {
        "matcher": "Edit|Write",
        "hooks": [
          {
            "type": "command",
            "command": "jq -r '.tool_input.file_path' | xargs npx prettier --write"
          }
        ]
      }
    ]
  }
}
```

### MCP Servers

- **Puppeteer**: Browser automation for testing payment flows
- **Atlassian**: Jira/Confluence integration (available to atlassian-specialist)
- **Unblocked**: Organizational context engine

### Extensive Permissions

The settings include pre-approved permissions for:

- Common shell commands (ls, cat, grep, find, etc.)
- Git operations (status, diff, log, branch, checkout, etc.)
- npm/npx commands
- Playwright and Jest testing
- GitHub CLI (`gh pr`, `gh issue`, etc.)
- Docker commands
- MCP tools (Atlassian, Puppeteer)
- WebFetch for documentation domains (Chakra UI, Stripe, React, etc.)

---

## Project-Specific Agents

Located in `.claude/agents/`. Each agent is specialized for a specific domain.

### pew-agent

**Purpose**: Payment Element WebComponent (PEW) package development

**Tools**: Read, Write, Edit, MultiEdit, Bash, Grep, Glob, TodoWrite

**Specialties**:

- Web component development and React-to-web-component bridging
- Build system management (webpack, multiple output formats)
- Browser compatibility and polyfills
- CDN deployment and demo application
- Integration support for third-party consumers

**Key Commands**:

```bash
./psw pewdev          # Start HTTPS dev server at https://localhost:3006
npm run build:pew     # Build all formats + demo
npm run test:pew      # Run Jest + Playwright tests
```

**When to Use**: Working on `packages/payment-element-webcomponent`

---

### payment-sdk-agent

**Purpose**: Core payment-sdk package development

**Tools**: Read, Write, Edit, MultiEdit, Bash, Grep, Glob, TodoWrite

**Specialties**:

- PaymentElement component and payment method forms
- Zustand state management stores
- Payment processor integrations (Stripe, PayPal, Adyen, TokenEx)
- React Hook Form for form management
- Code splitting for payment methods

**Key Commands**:

```bash
./psw start           # Start Pay-by-Link with SDK hot reload
./psw beng            # Test SDK in Booking Engine via yalc
./psw sdkbld          # Build SDK only
npm run test:payment-sdk
```

**When to Use**: Working on `packages/payment-sdk`

---

### payment-tokenization-agent

**Purpose**: PCI-compliant card tokenization library

**Tools**: Read, Write, Edit, MultiEdit, Bash, Grep, Glob, TodoWrite, WebFetch,
WebSearch, Puppeteer MCP tools

**Specialties**:

- Secure iframe card data collection (PCI compliance)
- TokenEx and Stripe tokenization
- Card brand detection and validation
- Gateway abstraction layer
- Browser automation for testing iframe interactions

**Critical Rule**: Card data MUST remain in secure iframes. Never expose raw
card data outside TokenEx/Stripe contexts.

**Key Commands**:

```bash
./psw ptbld           # Build payment-tokenization
npm run test:payment-tokenization
```

**When to Use**: Working on `packages/payment-tokenization`

---

### test-runner

**Purpose**: Testing specialist for Jest unit tests and Playwright integration

**Tools**: Read, Write, Edit, MultiEdit, Bash, Grep, Glob, TodoWrite

**Specialties**:

- Running and analyzing tests across all packages
- Test creation following project conventions
- Mock implementations for payment processors
- Debugging test failures

**Critical Rule**: Must report test results accurately. Claiming passing tests
failed (or vice versa) is emphasized as extremely important to avoid.

**Key Commands**:

```bash
./psw test            # Run all tests
npm run test:ci       # CI mode with coverage
npm run test:payment-sdk
npm run test:payment-tokenization
npm run test:pbl
npm run test:pew
```

---

### infra-expert

**Purpose**: GitHub Actions, CI/CD pipelines, deployment automation

**Tools**: All tools (full access)

**Specialties**:

- GitHub workflow development
- Version management and semantic releases
- Build and deployment automation
- Security and credential management
- Pipeline optimization

**Initialization**: Reads all `.github/workflows/` and `.github/actions/` files

**When to Use**: Creating/modifying workflows, deployment config, CI/CD

---

### atlassian-specialist

**Purpose**: Jira and Confluence operations

**Tools**: Read, Grep, Glob, Write, TodoWrite, all `mcp__atlassian__*` tools

**Specialties**:

- Creating, editing, searching Jira issues
- Reading Confluence documentation
- Linking code changes to tickets
- Understanding PAYM project context

**Cloud ID**: `cloudbeds.atlassian.net`

**When to Use**: Creating tickets, searching docs, linking work to Jira

---

### subagent-writer

**Purpose**: Creates new Claude Code subagents

**Tools**: Read, Write, Edit, Grep, Glob, TodoWrite

**Specialties**:

- Designing agent frontmatter and instructions
- Following project patterns and conventions
- Ensuring agents work with existing ecosystem

**When to Use**: Only when explicitly asked to create a new agent

---

## Project-Specific Commands

Located in `.claude/commands/`. Invoke with `/command-name`.

### /commit

**Category**: git

**Purpose**: Create conventional commit with proper formatting

**Features**:

- Analyzes staged changes
- Follows Conventional Commits format
- Uses package abbreviations (sdk, pt, pbl, pew, ffm, fl, cr)
- Generates concise commit messages focused on "why"
- Never adds "Co-Authored-By Claude"

**Example**: `fix(sdk): resolve payment method validation error`

---

### /create-pr

**Category**: git

**Purpose**: Create pull request with auto-generated description

**Features**:

- Analyzes all commits in branch
- Generates comprehensive PR description
- Simplifies to concise final version
- Links Jira tickets automatically
- Includes test plan for non-documentation changes

**Package-specific rules**: PEW PRs include steps to test at localhost:3006

---

### /create-jira-ticket

**Category**: jira

**Purpose**: Create Jira ticket in PAYM project

**Features**:

- Supports inline parameters (`type = bug | priority = blocker | ...`)
- Can gather context from PRs, files, or URLs
- Auto-assigns to Andrew Faulkner by default
- Formats description with Overview, Details, Acceptance Criteria

**Examples**:

```
/create-jira-ticket :: Fix payment validation bug
/create-jira-ticket :: type = bug | priority = blocker | Payment fails
/create-jira-ticket :: from PR #248 feedback
```

---

### /new-claude-command

**Category**: meta

**Purpose**: Create new Claude command for this project

**Features**:

- Creates command file in `.claude/commands/`
- Adds proper YAML frontmatter
- Follows project conventions

---

### /update-changelog

**Category**: docs

**Purpose**: Update changelog for a specific package

---

### /reread-claude

**Category**: meta

**Purpose**: Refresh understanding of CLAUDE.md files

---

### /write-standup-info

**Category**: docs

**Purpose**: Generate daily standup write-up based on recent work

---

### /open-property-puppeteer

**Category**: testing

**Purpose**: Open a Cloudbeds property using Puppeteer browser automation

---

## Project-Specific Skills

Located in `.claude/skills/`. Invoke with `/skill-name`.

### /promptpay-expert

**Purpose**: Expert knowledge on PromptPay (Thailand's payment system)

**When to Use**: Discussing Thai payment methods, QR code payments, dLocal API

### /claude-expertise (This Skill)

**Purpose**: Expert knowledge on Claude Code CLI and configuration

**When to Use**: Questions about Claude Code itself, creating agents/commands

---

## Templates

Located in `templates/claude/`.

### Skill Template: `skills/basic-info-skill-template/`

Template for creating new information-focused skills.

**Files**:

- `SKILL.md` - Skill template with placeholder sections
- `README.md` - Instructions for using the template

**How to Use**:

```bash
# Copy to project skills
cp -r templates/claude/skills/basic-info-skill-template .claude/skills/my-skill

# Or to personal skills
cp -r templates/claude/skills/basic-info-skill-template ~/.claude/skills/my-skill
```

**Template Structure**:

```markdown
---
name: { { skill-name } }
description: { { Brief description } }
---

# {{Skill Title}}

## Overview

{{Introduction}}

## Key Concepts

- **Concept 1** - Description
- **Concept 2** - Description

## How It Works

{{Flow diagram and explanation}}

## Technical Details

{{Tables, code examples, configurations}}

## Integration Guidelines

{{Codebase integration advice}}

## Reference

{{Quick reference lists}}
```

**Frontmatter Options**:

| Field                      | Required    | Description                                               |
| -------------------------- | ----------- | --------------------------------------------------------- |
| `name`                     | No          | Defaults to directory name                                |
| `description`              | Recommended | When to use this skill; Claude uses this for auto-invoke  |
| `when_to_use`              | No          | Additional trigger phrases appended to description        |
| `disable-model-invocation` | No          | Set true if only users should invoke                      |
| `user-invocable`           | No          | Set false to hide from `/` menu                           |
| `allowed-tools`            | No          | Tools pre-approved (no permission prompt) when active     |

---

## Package Abbreviations

Used in commits, tickets, and throughout the project:

| Abbreviation | Package                       |
| ------------ | ----------------------------- |
| sdk          | payment-sdk                   |
| pt           | payment-tokenization          |
| pbl          | pay-by-link                   |
| pew          | payment-element-webcomponent  |
| ffm          | feature-flag-manager-payments |
| fl           | frontend-logger               |
| cr           | card-reader                   |

---

## Creating New Claude Code Extensions

### Creating a New Agent

1. Use the `subagent-writer` agent or manually create
2. Place in `.claude/agents/agent-name.md`
3. Include frontmatter: name, description, tools, model
4. Follow patterns from existing agents (context loading, quality checks)

### Creating a New Command

1. Use `/new-claude-command` or manually create
2. Place in `.claude/commands/command-name.md`
3. Include frontmatter: category, description, allowed-tools
4. Add instructions for Claude to follow

### Creating a New Skill

1. Copy `templates/claude/skills/basic-info-skill-template/`
2. Place in `.claude/skills/skill-name/`
3. Edit `SKILL.md` with your content
4. Delete the template README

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
